"""
Flask web interface for the Critical Content Analyzer
"""

from flask import Flask, render_template, request, jsonify, send_file
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import json
import asyncio
import time
import bleach
from datetime import datetime
from threading import Lock

from pipeline_runner import PipelineRunner
from transcript_fetcher import TranscriptFetcher
from config import TOPIC_PROTOCOLS

app = Flask(__name__)

# Rate limiting setup
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["200 per day", "50 per hour"]
)

# Thread-safe job storage with TTL
class JobStore:
    def __init__(self, max_age_minutes=60):
        self.jobs = {}
        self.locks = {}
        self.last_access = {}
        self.max_age = max_age_minutes * 60
        self.global_lock = Lock()
    
    def _cleanup(self):
        """Remove expired jobs"""
        cutoff = time.time() - self.max_age
        with self.global_lock:
            expired = [k for k, v in self.last_access.items() if v < cutoff]
            for k in expired:
                self.jobs.pop(k, None)
                self.locks.pop(k, None)
                self.last_access.pop(k, None)
    
    def create(self, job_id):
        self._cleanup()
        with self.global_lock:
            self.locks[job_id] = Lock()
            self.last_access[job_id] = time.time()
    
    def get(self, job_id):
        self._cleanup()
        with self.global_lock:
            if job_id in self.jobs:
                self.last_access[job_id] = time.time()
                return self.jobs[job_id]
            return None
    
    def set(self, job_id, data):
        with self.global_lock:
            if job_id in self.locks:
                with self.locks[job_id]:
                    self.jobs[job_id] = data
                    self.last_access[job_id] = time.time()
    
    def acquire_lock(self, job_id):
        lock = self.locks.get(job_id)
        if lock:
            return lock.acquire(blocking=False)
        return False
    
    def release_lock(self, job_id):
        lock = self.locks.get(job_id)
        if lock:
            lock.release()

# Initialize thread-safe store
job_store = JobStore(max_age_minutes=60)

def sanitize_input(text, max_length=10000):
    """Sanitize user input to prevent XSS and injection"""
    if not isinstance(text, str):
        return ""
    text = text[:max_length]
    text = bleach.clean(text, tags=[], strip=True)
    return text

@app.route("/")
def index():
    return render_template("index.html", topics=TOPIC_PROTOCOLS.keys())

@app.route("/api/analyze", methods=["POST"])
@limiter.limit("10 per minute")
def analyze():
    data = request.json or {}
    
    url = sanitize_input(data.get("url", ""), max_length=2000)
    text = sanitize_input(data.get("text", ""), max_length=50000)
    topic = data.get("topic", "general")
    provider = data.get("provider", "groq")
    api_key = data.get("api_key", "").strip()
    
    if topic not in TOPIC_PROTOCOLS:
        return jsonify({"error": "Invalid topic"}), 400
    
    valid_providers = ["deepseek", "groq", "openrouter", "openai"]
    if provider not in valid_providers:
        return jsonify({"error": "Invalid provider"}), 400
    
    content = ""
    content_type = "text"
    
    if url:
        fetcher = TranscriptFetcher()
        result = fetcher.fetch(url)
        if result.error:
            return jsonify({"error": sanitize_input(result.error)}), 400
        content = result.transcript
        content_type = "youtube"
    elif text:
        content = text
    else:
        return jsonify({"error": "No content provided"}), 400
    
    if len(content) > 100000:
        return jsonify({"error": "Content too long (max 100k characters)"}), 400
    
    job_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    job_store.create(job_id)
    
    def run_analysis():
        try:
            runner = PipelineRunner(provider=provider, api_key=api_key or None)
            job_store.set(job_id, {
                "status": "running",
                "step": "initializing",
                "start_time": time.time()
            })
            state = asyncio.run(runner.run_full_pipeline(content, content_type, topic))
            job_store.set(job_id, {
                "status": "complete",
                "state": {
                    "content": state.content[:500] + "..." if len(state.content) > 500 else state.content,
                    "content_type": state.content_type,
                    "topic_key": state.topic_key,
                    "extractor": _result_to_dict(state.extractor),
                    "verifier": _result_to_dict(state.verifier),
                    "bias_analyst": _result_to_dict(state.bias_analyst),
                    "expander": _result_to_dict(state.expander),
                    "synthesizer": _result_to_dict(state.synthesizer),
                    "current_step": state.current_step,
                    "errors": state.errors
                },
                "cost": runner.llm.get_cost_summary(),
                "end_time": time.time()
            })
        except Exception as e:
            import traceback
            job_store.set(job_id, {
                "status": "error",
                "error": str(e),
                "traceback": traceback.format_exc(),
                "end_time": time.time()
            })
    
    import threading
    thread = threading.Thread(target=run_analysis, daemon=True)
    thread.start()
    
    return jsonify({"job_id": job_id})

@app.route("/api/status/<job_id>")
@limiter.limit("30 per minute")
def status(job_id):
    job_id = sanitize_input(job_id, max_length=100)
    job = job_store.get(job_id)
    if not job:
        return jsonify({"error": "Job not found or expired"}), 404
    
    response = {
        "status": job.get("status"),
        "step": job.get("step", "unknown")
    }
    
    if job["status"] == "complete":
        state = job["state"]
        response["results"] = {
            "extractor": state.get("extractor"),
            "verifier": state.get("verifier"),
            "bias_analyst": state.get("bias_analyst"),
            "expander": state.get("expander"),
            "synthesizer": state.get("synthesizer")
        }
        response["cost"] = job.get("cost", {})
        response["duration_seconds"] = round(job.get("end_time", 0) - job.get("start_time", 0), 2)
    elif job["status"] == "error":
        response["error"] = job.get("error", "Unknown error")
        if app.debug:
            response["traceback"] = job.get("traceback", "")
    
    return jsonify(response)

@app.route("/api/chat", methods=["POST"])
@limiter.limit("20 per minute")
def chat():
    data = request.json or {}
    
    job_id = sanitize_input(data.get("job_id", ""), max_length=100)
    message = sanitize_input(data.get("message", ""), max_length=5000)
    history = data.get("history", [])
    
    if not isinstance(history, list):
        return jsonify({"error": "Invalid history format"}), 400
    
    sanitized_history = []
    for msg in history[-10:]:
        if isinstance(msg, dict) and "role" in msg and "content" in msg:
            sanitized_history.append({
                "role": msg["role"] if msg["role"] in ["user", "assistant"] else "user",
                "content": sanitize_input(msg["content"], max_length=5000)
            })
    
    if not message:
        return jsonify({"error": "Message required"}), 400
    
    job = job_store.get(job_id)
    if not job or job.get("status") != "complete":
        return jsonify({"error": "Analysis not complete or expired"}), 400
    
    try:
        from llm import LLMClient
        from agents import AgentRunner
        
        api_key = request.headers.get("X-API-Key", "").strip() or None
        llm = LLMClient(provider="groq", api_key=api_key)
        agent_runner = AgentRunner(llm, None)
        
        state_data = job["state"]
        context = {
            "extractor": state_data.get("extractor", {}).get("output", {}),
            "verifier": state_data.get("verifier", {}).get("output", {}),
            "bias": state_data.get("bias_analyst", {}).get("output", {}),
            "expander": state_data.get("expander", {}).get("output", {}),
            "synthesizer": state_data.get("synthesizer", {}).get("output", {})
        }
        
        response = agent_runner.chat(message, sanitized_history, context, state_data.get("topic_key", "general"))
        
        return jsonify({"response": response})
    except Exception as e:
        import traceback
        return jsonify({"error": "Chat processing failed", "details": str(e)}), 500

def _result_to_dict(result):
    if not result:
        return {"status": "not_run"}
    return {
        "status": result.status,
        "output": result.output,
        "error": result.error,
        "search_results": result.search_results
    }

if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000, threaded=True)
