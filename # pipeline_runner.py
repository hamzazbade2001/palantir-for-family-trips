# pipeline_runner.py
"""
Main orchestrator for running the multi-agent pipeline
"""

import asyncio
import json
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from datetime import datetime

from config import TOPIC_PROTOCOLS
from llm import LLMClient
from search_client import SearchClient
from agents import AgentRunner, AgentResult
from transcript_fetcher import TranscriptFetcher

@dataclass
class PipelineState:
    content: str
    content_type: str  # "youtube", "text", "article"
    topic_key: str
    
    # Agent outputs
    extractor: Optional[AgentResult] = None
    verifier: Optional[AgentResult] = None
    bias_analyst: Optional[AgentResult] = None
    expander: Optional[AgentResult] = None
    synthesizer: Optional[AgentResult] = None
    
    # Status
    current_step: str = "idle"
    completed_steps: List[str] = None
    errors: List[str] = None
    
    def __post_init__(self):
        if self.completed_steps is None:
            self.completed_steps = []
        if self.errors is None:
            self.errors = []

class PipelineRunner:
    def __init__(self, provider: str = "groq", api_key: Optional[str] = None):
        self.llm = LLMClient(provider, api_key)
        self.search = SearchClient()
        self.agents = AgentRunner(self.llm, self.search)
        self.state: Optional[PipelineState] = None
    
    async def run_full_pipeline(self, 
                               content: str, 
                               content_type: str = "text",
                               topic_key: str = "general") -> PipelineState:
        """Run all agents with parallel execution where possible"""
        
        self.state = PipelineState(
            content=content,
            content_type=content_type,
            topic_key=topic_key
        )
        
        print(f"🚀 Starting pipeline analysis ({content_type}, topic: {topic_key})")
        print("=" * 60)
        
        # Wave 1: Extractor and Bias Analyst (parallel)
        self.state.current_step = "extraction_bias"
        print("\n📋 Wave 1: Extraction & Bias Analysis (parallel)")
        
        extractor_task = asyncio.create_task(
            asyncio.to_thread(self.agents.run_extractor, content, topic_key)
        )
        bias_task = asyncio.create_task(
            asyncio.to_thread(self.agents.run_bias_analyst, content, topic_key)
        )
        
        self.state.extractor = await extractor_task
        self.state.bias_analyst = await bias_task
        
        self._print_result("Extractor", self.state.extractor)
        self._print_result("Bias Analyst", self.state.bias_analyst)
        
        if self.state.extractor.status == "error":
            self.state.errors.append(f"Extractor failed: {self.state.extractor.error}")
            return self.state
        
        # Wave 2: Verifier and Expander (depend on Extractor)
        self.state.current_step = "verification_expansion"
        print("\n🔍 Wave 2: Verification & Context Expansion (parallel)")
        
        verifier_task = asyncio.create_task(
            asyncio.to_thread(
                self.agents.run_verifier,
                content,
                self.state.extractor.output or {},
                topic_key
            )
        )
        expander_task = asyncio.create_task(
            asyncio.to_thread(
                self.agents.run_expander,
                content,
                self.state.extractor.output or {},
                topic_key
            )
        )
        
        self.state.verifier = await verifier_task
        self.state.expander = await expander_task
        
        self._print_result("Verifier", self.state.verifier)
        self._print_result("Expander", self.state.expander)
        
        # Wave 3: Synthesizer (depends on all)
        self.state.current_step = "synthesis"
        print("\n🎯 Wave 3: Final Synthesis")
        
        self.state.synthesizer = await asyncio.to_thread(
            self.agents.run_synthesizer,
            content,
            self.state.extractor.output or {},
            self.state.verifier.output or {},
            self.state.bias_analyst.output or {},
            self.state.expander.output or {},
            topic_key
        )
        
        self._print_result("Synthesizer", self.state.synthesizer)
        
        self.state.current_step = "complete"
        print("\n" + "=" * 60)
        print(f"✅ Pipeline complete! Total cost: ${self.llm.total_cost:.4f}")
        
        return self.state
    
    def _print_result(self, name: str, result: AgentResult):
        """Pretty print agent result"""
        icon = "✅" if result.status == "complete" else "❌"
        search_icon = "🔍" if result.search_results else ""
        print(f"  {icon} {name} {search_icon}")
        if result.status == "error":
            print(f"     Error: {result.error}")
        if result.search_results:
            for sr in result.search_results:
                print(f"     Searched: {sr['query']} ({sr['results']} results)")
    
    def save_report(self, filename: Optional[str] = None) -> str:
        """Save full analysis to file"""
        if not self.state:
            raise ValueError("No analysis to save")
        
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"analysis_{timestamp}.json"
        
        report = {
            "metadata": {
                "timestamp": datetime.now().isoformat(),
                "content_type": self.state.content_type,
                "topic": self.state.topic_key,
                "cost": self.llm.get_cost_summary()
            },
            "content_preview": self.state.content[:500] + "..." if len(self.state.content) > 500 else self.state.content,
            "analysis": {
                "extractor": self._result_to_dict(self.state.extractor),
                "verifier": self._result_to_dict(self.state.verifier),
                "bias_analyst": self._result_to_dict(self.state.bias_analyst),
                "expander": self._result_to_dict(self.state.expander),
                "synthesizer": self._result_to_dict(self.state.synthesizer)
            }
        }
        
        with open(filename, 'w') as f:
            json.dump(report, f, indent=2)
        
        return filename
    
    def _result_to_dict(self, result: Optional[AgentResult]) -> Dict:
        if not result:
            return {"status": "not_run"}
        return {
            "status": result.status,
            "output": result.output,
            "error": result.error,
            "search_results": result.search_results
        }
    
    def chat(self, message: str, history: List[Dict] = None) -> str:
        """Interactive chat with analysis context"""
        if not self.state:
            return "No analysis loaded. Run pipeline first."
        
        if history is None:
            history = []
        
        context = {
            "extractor": self.state.extractor.output if self.state.extractor else {},
            "verifier": self.state.verifier.output if self.state.verifier else {},
            "bias": self.state.bias_analyst.output if self.state.bias_analyst else {},
            "expander": self.state.expander.output if self.state.expander else {},
            "synthesizer": self.state.synthesizer.output if self.state.synthesizer else {}
        }
        
        return self.agents.chat(message, history, context, self.state.topic_key)

# CLI interface
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Critical Content Analyzer")
    parser.add_argument("--url", help="YouTube URL to analyze")
    parser.add_argument("--file", help="Text file to analyze")
    parser.add_argument("--text", help="Direct text to analyze")
    parser.add_argument("--topic", choices=list(TOPIC_PROTOCOLS.keys()), default="general")
    parser.add_argument("--provider", choices=["deepseek", "groq", "openrouter", "openai"], default="groq")
    parser.add_argument("--interactive", action="store_true", help="Enter chat mode after analysis")
    
    args = parser.parse_args()
    
    # Get content
    content = ""
    content_type = "text"
    
    if args.url:
        fetcher = TranscriptFetcher()
        result = fetcher.fetch(args.url)
        if result.error:
            print(f"Error fetching transcript: {result.error}")
            exit(1)
        content = result.transcript
        content_type = "youtube"
        print(f"Fetched transcript ({len(content)} chars, language: {result.language})")
    elif args.file:
        with open(args.file) as f:
            content = f.read()
    elif args.text:
        content = args.text
    else:
        print("Please provide --url, --file, or --text")
        exit(1)
    
    # Run pipeline
    runner = PipelineRunner(provider=args.provider)
    state = asyncio.run(runner.run_full_pipeline(content, content_type, args.topic))
    
    # Save report
    filename = runner.save_report()
    print(f"\n💾 Report saved to: {filename}")
    
    # Interactive chat
    if args.interactive:
        print("\n💬 Chat mode (type 'quit' to exit)")
        history = []
        while True:
            user_input = input("\nYou: ")
            if user_input.lower() in ['quit', 'exit', 'q']:
                break
            response = runner.chat(user_input, history)
            print(f"\nAssistant: {response}")
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": response})