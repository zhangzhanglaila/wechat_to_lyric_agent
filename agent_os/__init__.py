"""
agent_os - WeChat2Song generation engines.

Public modules:
- melody_generator : deterministic motif-based melody generation
- audio_engine     : MIDI arrangement, formant singing synth, mixing/mastering
- legacy           : previous experimental engine (Agent OS kernel, art_layer,
                     integration). Kept for the CLI (`cli/chat2lyric_agent.py`);
                     the web backend no longer depends on it.
"""

__version__ = "2.0.0"
