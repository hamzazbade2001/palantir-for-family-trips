"""
Configuration and API setup for the Critical Content Analyzer
"""

import os
from dataclasses import dataclass
from typing import Dict, Optional

# Provider configurations
PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "env_key": "DEEPSEEK_API_KEY"
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "env_key": "GROQ_API_KEY"
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "anthropic/claude-3.5-sonnet",
        "env_key": "OPENROUTER_API_KEY"
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY"
    }
}

# Cost per 1K tokens (input, output)
COST_TABLE = {
    "deepseek-chat": (0.00014, 0.00028),
    "llama-3.3-70b-versatile": (0.00059, 0.00079),
    "anthropic/claude-3.5-sonnet": (0.003, 0.015),
    "gpt-4o-mini": (0.00015, 0.00060)
}

# Topic-specific protocols
TOPIC_PROTOCOLS = {
    "health": """
Health Content Protocol:
- Scrutinize medical claims against established evidence
- Distinguish between peer-reviewed research and anecdotal evidence
- Flag treatments not approved by major health authorities (FDA, EMA, WHO)
- Check for cherry-picked studies or misrepresented clinical trial results
- Identify conflicts of interest (pharma funding, supplement sales)
- Verify credentials of medical experts cited
""",
    "finance": """
Finance Content Protocol:
- Distinguish between regulated investment advice and opinion
- Verify claims about market performance with actual data
- Flag "get rich quick" schemes and unrealistic returns
- Check for undisclosed affiliate relationships or pump-and-dump patterns
- Verify credentials of financial experts (CFA, CFP, SEC registration)
- Identify conflicts of interest (positions disclosed, sponsor relationships)
""",
    "geopolitics": """
Geopolitics Content Protocol:
- Identify state-affiliated media and potential propaganda
- Check for decontextualized footage or images
- Verify claims against multiple independent sources
- Flag emotional manipulation tactics (fear, outrage, tribalism)
- Identify both-sidesism false equivalence or omission of relevant context
- Check dates and locations of claimed events
""",
    "technology": """
Technology Content Protocol:
- Distinguish between demonstrated capabilities and marketing claims
- Verify technical specifications against official documentation
- Check for AI-generated or manipulated media (deepfakes)
- Identify hype cycles vs. actual product availability
- Verify security claims with CVE databases and expert analysis
- Check for undisclosed sponsorships in reviews
""",
    "general": """
General Content Protocol:
- Apply universal critical thinking standards
- Check for logical fallacies and rhetorical manipulation
- Verify extraordinary claims require extraordinary evidence
- Identify emotional manipulation and outrage amplification
- Check source credibility and expertise relevance
"""
}

@dataclass
class AgentConfig:
    temperature: float = 0.3
    max_tokens: int = 4000
    expect_json: bool = True
    allow_search: bool = False
