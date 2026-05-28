"""
YouTube transcript and metadata extraction
"""

from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import TranscriptsDisabled, NoTranscriptFound
import re
from typing import Optional, Dict, List
from dataclasses import dataclass

@dataclass
class VideoMetadata:
    title: Optional[str]
    channel: Optional[str]
    duration: Optional[str]
    view_count: Optional[str]
    upload_date: Optional[str]
    description: Optional[str]

@dataclass
class TranscriptResult:
    video_id: str
    transcript: str
    language: str
    is_translated: bool
    metadata: Optional[VideoMetadata]
    error: Optional[str] = None

class TranscriptFetcher:
    @staticmethod
    def extract_video_id(url: str) -> Optional[str]:
        patterns = [
            r'(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/|youtube\.com\/v\/|youtube\.com\/shorts\/)([a-zA-Z0-9_-]{11})',
            r'youtube\.com\/watch\?.*v=([a-zA-Z0-9_-]{11})',
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None
    
    def fetch(self, url: str, prefer_language: str = "en") -> TranscriptResult:
        video_id = self.extract_video_id(url)
        if not video_id:
            return TranscriptResult(
                video_id="",
                transcript="",
                language="",
                is_translated=False,
                metadata=None,
                error="Invalid YouTube URL"
            )
        
        try:
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id, languages=[prefer_language])
            language = prefer_language
            is_translated = False
        except (TranscriptsDisabled, NoTranscriptFound):
            try:
                transcript_list = YouTubeTranscriptApi.get_transcript(video_id)
                language = "auto"
                is_translated = False
            except Exception as e:
                return TranscriptResult(
                    video_id=video_id,
                    transcript="",
                    language="",
                    is_translated=False,
                    metadata=None,
                    error=f"Transcript unavailable: {str(e)}"
                )
        transcript_text = " ".join([entry["text"] for entry in transcript_list])
        transcript_text = re.sub(r'\s+', ' ', transcript_text).strip()
        return TranscriptResult(
            video_id=video_id,
            transcript=transcript_text,
            language=language,
            is_translated=is_translated,
            metadata=None
        )
    
    def fetch_with_timestamps(self, url: str, prefer_language: str = "en") -> Dict:
        video_id = self.extract_video_id(url)
        if not video_id:
            return {"error": "Invalid URL"}
        
        try:
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id, languages=[prefer_language])
            return {
                "video_id": video_id,
                "entries": transcript_list,
                "language": prefer_language
            }
        except Exception as e:
            return {"error": str(e)}
