"""
Provider-agnostic LLM client with retry logic and cost tracking
"""

import os
import time
from typing import List, Dict, Optional, Any
from openai import OpenAI
from config import PROVIDERS, COST_TABLE

class LLMClient:
    def __init__(self, provider: str = "groq", api_key: Optional[str] = None):
        self.provider = provider
        config = PROVIDERS.get(provider, PROVIDERS["groq"])
        
        self.api_key = api_key or os.getenv(config["env_key"])
        if not self.api_key:
            raise ValueError(f"API key required. Set {config['env_key']} or pass api_key")
        
        self.client = OpenAI(
            base_url=config["base_url"],
            api_key=self.api_key
        )
        self.model = config["model"]
        self.total_cost = 0.0
        self.total_tokens = {"input": 0, "output": 0}
    
    def chat(self, 
             system: str, 
             messages: List[Dict[str, str]], 
             temperature: float = 0.3,
             max_tokens: int = 4000,
             expect_json: bool = False,
             retries: int = 3) -> str:
        """Send chat completion with retry logic"""
        
        formatted_messages = [{"role": "system", "content": system}]
        formatted_messages.extend(messages)
        
        kwargs = {
            "model": self.model,
            "messages": formatted_messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        if expect_json:
            kwargs["response_format"] = {"type": "json_object"}
        
        for attempt in range(retries):
            try:
                response = self.client.chat.completions.create(**kwargs)
                
                # Track costs
                usage = getattr(response, "usage", None)
                if usage:
                    prompt_tokens = getattr(usage, "prompt_tokens", 0)
                    completion_tokens = getattr(usage, "completion_tokens", 0)
                    self.total_tokens["input"] += prompt_tokens
                    self.total_tokens["output"] += completion_tokens
                    
                    cost_rate = COST_TABLE.get(self.model, (0.001, 0.002))
                    cost = (prompt_tokens * cost_rate[0] + 
                            completion_tokens * cost_rate[1]) / 1000
                    self.total_cost += cost
                
                return response.choices[0].message.content
                
            except Exception as e:
                if attempt == retries - 1:
                    raise e
                time.sleep(2 ** attempt)
    
    def chat_json(self, system: str, messages: List[Dict[str, str]], **kwargs) -> Dict:
        """Convenience wrapper for JSON responses"""
        import json
        response = self.chat(system, messages, expect_json=True, **kwargs)
        try:
            return json.loads(response)
        except ValueError:
            if "```json" in response:
                json_str = response.split("```json")[1].split("```")[0]
                return json.loads(json_str)
            raise
    
    def get_cost_summary(self) -> Dict[str, Any]:
        return {
            "total_cost_usd": round(self.total_cost, 4),
            "total_tokens": self.total_tokens,
            "provider": self.provider,
            "model": self.model
        }
