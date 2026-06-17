"""
chatbot_routes.py
-----------------
Flask blueprint exposing the RAG chatbot API under /api/chatbot.

Endpoints
---------
POST /api/chatbot/chat
    Body:    {"query": "what is a stop-loss order?"}
    Success: {"answer": "..."}   HTTP 200
    Error:   {"error":  "..."}   HTTP 400 / 500
"""

from flask import Blueprint, request, jsonify
from services.rag_service import answer_question

chatbot_bp = Blueprint("chatbot", __name__)


@chatbot_bp.route("/chat", methods=["POST"])
def chat():
    """Answer a user question using the RAG knowledge base."""
    data  = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()

    if not query:
        return jsonify({"error": "The 'query' field is required and must not be empty."}), 400

    result = answer_question(query)

    # Surface service-level errors as HTTP 500
    if "error" in result:
        return jsonify(result), 500

    return jsonify(result), 200
