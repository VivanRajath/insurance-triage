"""Proves the Lyzr connection with one real call: python -m scripts.check_lyzr"""
from app.agents.definitions import AGENTS
from scripts.check_agents import main

main(next((m for m in AGENTS["extraction"].models if m.startswith("lyzr:")), "lyzr:openai/gpt-5.2"))
