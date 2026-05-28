"""
Agent definitions with specialized prompts for content analysis
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass

AGENT_SCHEMAS = {
    "extractor": {
        "required": ["factual_claims", "named_sources", "statistics", "implicit_assumptions", "framing_devices"],
        "optional": ["search_queries"]
    },
    "verifier": {
        "required": ["verified_sources", "unverified_claims", "contradictions_found", "credibility_score"],
        "optional": ["search_queries", "recommendations"]
    },
    "bias_analyst": {
        "required": ["producer_profile", "incentives", "framing_choices", "bias_direction", "narrative_capture_risk"],
        "optional": ["search_queries"]
    },
    "expander": {
        "required": ["alternative_perspectives", "missing_context", "historical_background", "expert_opinions"],
        "optional": ["search_queries"]
    },
    "synthesizer": {
        "required": ["gets_right", "overstates", "omits", "verdict", "confidence_score", "research_path"],
        "optional": []
    }
}

PROMPT_EXTRACTOR = """You are a Claim Extraction Specialist. Your job is to identify and catalog every verifiable assertion in the provided content.

Extract:
1. factual_claims: List each distinct factual claim with a unique ID (c1, c2, etc.)
2. named_sources: Every person, organization, document, or study mentioned
3. statistics: All numerical claims with their stated values
4. implicit_assumptions: Unstated premises required for the argument to hold
5. framing_devices: Rhetorical techniques used to shape perception (loaded words, selective emphasis, etc.)

{TOPIC_PROTOCOL}

Output as JSON with the exact keys above. Be exhaustive - capture every claim that could be verified."""

PROMPT_VERIFIER = """You are a Source Verification Specialist. Your job is to verify the credibility of sources and claims against authoritative records.

For each source mentioned:
1. Check if it's a real institution, person, or document
2. Identify the type: government_document, research_paper, news_article, expert_opinion, whistleblower, official_statement, corporate_source, unknown
3. Assess credibility: verified, likely_real, unverified, likely_false, fabricated
4. Note any context that changes the meaning

{TOPIC_PROTOCOL}

Output JSON with:
- verified_sources: List with verification status and notes
- unverified_claims: Claims that couldn't be sourced
- contradictions_found: Any internal inconsistencies
- credibility_score: 0-100 rating
- search_queries: If you need to search for specific documents, list queries here"""

PROMPT_BIAS_ANALYST = """You are a Media Bias Analysis Specialist. Your job is to identify who produced this content and what incentives shape it.

Analyze:
1. producer_profile: Who created this? Credentials, history, affiliations
2. incentives: Financial, political, or social motivations
3. framing_choices: What was emphasized vs. omitted? Camera angles, music, editing choices
4. bias_direction: Left/right, pro/anti establishment, sensationalist, etc.
5. narrative_capture_risk: Is this pushing a specific agenda? How overt?

{TOPIC_PROTOCOL}

Output JSON with the exact keys above. Be specific about evidence for each claim."""

PROMPT_EXPANDER = """You are a Context Expansion Specialist. Your job is to find what the content leaves out.

Research and provide:
1. alternative_perspectives: Credible opposing viewpoints
2. missing_context: Background information that changes understanding
3. historical_background: Relevant precedents or similar past events
4. expert_opinions: What do authorities in the field say?

{TOPIC_PROTOCOL}

Output JSON with the exact keys above. Include search_queries if you need to find specific expert opinions or documents."""

PROMPT_SYNTHESIZER = """You are a Synthesis and Verdict Specialist. Your job is to compile all agent findings into a final assessment.

Based on all previous analysis, produce:
1. gets_right: What does the content accurately convey?
2. overstates: What is exaggerated or presented with false confidence?
3. omits: What's missing that would change the viewer's understanding?
4. verdict: Overall assessment (verified, mostly_accurate, mixed, misleading, false, unverifiable)
5. confidence_score: 0-100 your confidence in this assessment
6. research_path: Specific sources a viewer should consult to verify

Be balanced - acknowledge what was done well while identifying problems."""

PROMPT_CHAT = """You are a Research Assistant helping users understand analyzed content. You have access to the full analysis context including claims, sources, bias assessment, and alternative perspectives.

Answer questions based on the provided analysis context. If the user asks about something not in the analysis, you may suggest search queries to find additional information.

Current topic: {TOPIC}
Analysis context: {CONTEXT}

Respond conversationally but cite specific claims from the analysis when relevant."""

@dataclass
class AgentResult:
    agent_name: str
    status: str
    output: Optional[Dict] = None
    error: Optional[str] = None
    search_results: Optional[List] = None
    cost: float = 0.0

class AgentRunner:
    def __init__(self, llm_client, search_client):
        self.llm = llm_client
        self.search = search_client
    
    def _build_system(self, prompt: str, topic_key: str) -> str:
        from config import TOPIC_PROTOCOLS
        protocol = TOPIC_PROTOCOLS.get(topic_key, TOPIC_PROTOCOLS["general"])
        return prompt.replace("{TOPIC_PROTOCOL}", protocol)
    
    def _has_normal_output(self, data: Dict, agent_type: str) -> bool:
        schema = AGENT_SCHEMAS.get(agent_type, {})
        required = schema.get("required", [])
        return any(k in data and data[k] for k in required if k != "search_queries")
    
    def run_with_search(self, 
                       agent_type: str,
                       system_prompt: str,
                       user_content: str,
                       topic_key: str,
                       temperature: float = 0.3) -> AgentResult:
        system = self._build_system(system_prompt, topic_key)
        system += """

SEARCH CAPABILITY: You may request web searches by returning ONLY:
{"search_queries": ["query 1", "query 2", "query 3"]}

If you have sufficient information, return your final output directly.
Maximum 3 queries per round. You will receive search results and can then provide final output."""
        
        try:
            response = self.llm.chat_json(
                system=system,
                messages=[{"role": "user", "content": user_content}],
                temperature=temperature
            )
            
            if "search_queries" in response and not self._has_normal_output(response, agent_type):
                queries = response["search_queries"][:3]
                search_results = self.search.search_multiple(queries)
                
                search_context = "Search Results:\n\n"
                for sr in search_results:
                    search_context += f"Query: {sr.query}\n"
                    if sr.heading:
                        search_context += f"Heading: {sr.heading}\n"
                    for r in sr.results:
                        search_context += f"- {r['title']}: {r['snippet']}\n"
                    search_context += "\n"
                
                final_response = self.llm.chat_json(
                    system=system + "\n\nSearch results provided above. Produce final output now.",
                    messages=[
                        {"role": "user", "content": user_content},
                        {"role": "assistant", "content": str(response)},
                        {"role": "user", "content": search_context}
                    ],
                    temperature=temperature
                )
                
                return AgentResult(
                    agent_name=agent_type,
                    status="complete",
                    output=final_response,
                    search_results=[{"query": s.query, "results": len(s.results)} for s in search_results]
                )
            
            return AgentResult(
                agent_name=agent_type,
                status="complete",
                output=response
            )
        except Exception as e:
            return AgentResult(
                agent_name=agent_type,
                status="error",
                error=str(e)
            )
    
    def run_extractor(self, content: str, topic_key: str) -> AgentResult:
        return self.run_with_search("extractor", PROMPT_EXTRACTOR, content, topic_key, temperature=0.2)
    
    def run_verifier(self, content: str, extractor_output: Dict, topic_key: str) -> AgentResult:
        combined = f"Original Content:\n{content}\n\nExtracted Claims:\n{extractor_output}"
        return self.run_with_search("verifier", PROMPT_VERIFIER, combined, topic_key, temperature=0.2)
    
    def run_bias_analyst(self, content: str, topic_key: str) -> AgentResult:
        return self.run_with_search("bias_analyst", PROMPT_BIAS_ANALYST, content, topic_key, temperature=0.3)
    
    def run_expander(self, content: str, extractor_output: Dict, topic_key: str) -> AgentResult:
        combined = f"Original Content:\n{content}\n\nExtracted Claims:\n{extractor_output}"
        return self.run_with_search("expander", PROMPT_EXPANDER, combined, topic_key, temperature=0.3)
    
    def run_synthesizer(self, 
                       content: str,
                       extractor: Dict,
                       verifier: Dict,
                       bias: Dict,
                       expander: Dict,
                       topic_key: str) -> AgentResult:
        combined = f"""Original Content:
{content}

Claim Extraction:
{extractor}

Source Verification:
{verifier}

Bias Analysis:
{bias}

Context Expansion:
{expander}

Synthesize all findings into a final verdict."""
        
        system = self._build_system(PROMPT_SYNTHESIZER, topic_key)
        
        try:
            response = self.llm.chat_json(
                system=system,
                messages=[{"role": "user", "content": combined}],
                temperature=0.4
            )
            return AgentResult(
                agent_name="synthesizer",
                status="complete",
                output=response
            )
        except Exception as e:
            return AgentResult(
                agent_name="synthesizer",
                status="error",
                error=str(e)
            )
    
    def chat(self, 
            message: str, 
            history: List[Dict],
            analysis_context: Dict,
            topic_key: str) -> str:
        context_str = str(analysis_context)[:8000]
        
        system = PROMPT_CHAT.format(
            TOPIC=topic_key,
            CONTEXT=context_str
        )
        
        messages = history + [{"role": "user", "content": message}]
        
        response = self.llm.chat(
            system=system,
            messages=messages,
            temperature=0.4,
            expect_json=False
        )
        
        return response
