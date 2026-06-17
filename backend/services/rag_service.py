"""
rag_service.py
--------------
RAG pipeline for InvestMate's KB assistant.

Strategy
--------
• The FAISS index is built **lazily** on the first incoming query and then
  cached in module-level state for the lifetime of the Flask process.
• Thread-safe: a Lock prevents concurrent builds on parallel first requests.
• All secrets are read from environment variables (GOOGLE_API_KEY).
• The PDF is resolved relative to this file's location so the path is
  correct regardless of the working directory Flask is launched from.
"""

import os
import logging
from pathlib import Path
from threading import Lock

logger = logging.getLogger(__name__)

# ── Path resolution ───────────────────────────────────────────────────────────
# Layout:  <project_root>/
#            backend/services/rag_service.py   ← this file
#            rag chatbot/KB.pdf
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_KB_PDF_PATH  = _PROJECT_ROOT / "backend" / "KB.pdf"

# ── Singleton state ───────────────────────────────────────────────────────────
_rag_lock    = Lock()
_retriever   = None   # LangChain BaseRetriever, set after first successful build
_index_error = None   # str error message if build failed permanently


def _build_index() -> None:
    """
    Load the PDF, split into chunks, embed with Google Generative AI,
    and store in an in-memory FAISS vector store.
    Sets the module-level `_retriever` or `_index_error`.
    Must be called inside `_rag_lock`.
    """
    global _retriever, _index_error

    try:
        # Validate environment
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if not api_key:
            raise EnvironmentError(
                "GOOGLE_API_KEY is not set. Add it to backend/.env."
            )

        # Validate PDF
        if not _KB_PDF_PATH.exists():
            raise FileNotFoundError(
                f"Knowledge-base PDF not found at: {_KB_PDF_PATH}\n"
                "Ensure 'rag chatbot/KB.pdf' exists in the project root."
            )

        logger.info(f"[RAG] Loading knowledge base from: {_KB_PDF_PATH}")

        # Import heavy deps here to keep startup fast when chatbot is unused
        from langchain_community.document_loaders import PyPDFLoader
        from langchain_text_splitters import RecursiveCharacterTextSplitter
        from langchain_community.vectorstores import FAISS
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        # Load + split
        loader = PyPDFLoader(str(_KB_PDF_PATH))
        raw_docs = loader.load()
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=150,
        )
        chunks = splitter.split_documents(raw_docs)
        logger.info(f"[RAG] Loaded {len(raw_docs)} pages → {len(chunks)} chunks")

        # Embed + index
        embeddings = GoogleGenerativeAIEmbeddings(
            model="models/gemini-embedding-001",
            google_api_key=api_key,
        )
        vectorstore = FAISS.from_documents(chunks, embeddings)
        _retriever  = vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": 6},
        )
        logger.info("[RAG] FAISS index ready.")

    except Exception as exc:
        _index_error = str(exc)
        logger.error(f"[RAG] Index build failed: {exc}")


def _get_retriever():
    """Return (retriever, error_str). Builds the index on first call."""
    global _retriever, _index_error

    # Fast path — already built (or already failed)
    if _retriever is not None or _index_error is not None:
        return _retriever, _index_error

    # First call: acquire lock and build
    with _rag_lock:
        # Re-check inside lock (another thread may have built while we waited)
        if _retriever is None and _index_error is None:
            _build_index()

    return _retriever, _index_error


# ── Public API ────────────────────────────────────────────────────────────────

def answer_question(query: str, context_symbol: str = None) -> dict:
    """
    Run the full RAG pipeline for `query`.
    `context_symbol` is optional (e.g. 'TCS.NS') to give the bot situational awareness.


    Returns
    -------
    {"answer": str}  on success
    {"error":  str}  on failure
    """
    query = (query or "").strip()
    if not query:
        return {"error": "Query must not be empty."}

    retriever, err = _get_retriever()
    if err:
        return {"error": f"Knowledge base unavailable: {err}"}

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_classic.chains.combine_documents import create_stuff_documents_chain
        from langchain_classic.chains import create_retrieval_chain

        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash",
            google_api_key=api_key,
            temperature=0,
        )

        # Build a situational prefix if the user is looking at a specific stock
        situational_context = ""
        if context_symbol:
            situational_context = f"The user is currently viewing the stock: {context_symbol}. If they ask 'this stock' or 'it', they mean {context_symbol}.\n\n"

        system_prompt = (
            "You are InvestMate's intelligent financial assistant. "
            "You have access to a specific InvestMate knowledge base, but you are also a general finance expert.\n\n"
            f"{situational_context}"
            "Instructions:\n"
            "1. If the user asks about InvestMate-specific guidelines, Indian markets (NSE/BSE), or specific companies mentioned in the context below, use ONLY the retrieved context.\n"
            "2. If the user asks a general financial or trading question (e.g., 'what is a stop-loss order?', 'how does RSI work?'), and the context doesn't cover it fully, use your general expertise to give a helpful, educational answer.\n"
            "3. If the user asks about LIVE market prices, stock recommendations, or real-time news, explicitly state that you do not have access to live real-time market data.\n"
            "4. Keep your answers concise, structured, and easy to read.\n\n"
            "Knowledge Base Context:\n{context}"
        )

        prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            ("human", "{input}"),
        ])

        qa_chain  = create_stuff_documents_chain(llm, prompt)
        rag_chain = create_retrieval_chain(retriever, qa_chain)

        result = rag_chain.invoke({"input": query})
        answer = result.get("answer", "").strip() or "No answer was returned."
        return {"answer": answer}

    except Exception as exc:
        logger.error(f"[RAG] answer_question failed: {exc}")
        return {"error": f"Failed to generate answer: {str(exc)}"}
