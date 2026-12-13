#!/usr/bin/env bash
# One-time setup of Module 4 inside the existing Codespace (or any machine with Python 3.11+).
# Run from the repository root or from this folder:   bash module-4-advanced-rag/setup_codespace.sh
set -e
cd "$(dirname "$0")"

echo "1/4 Installing Python packages ..."
pip install -q -r requirements.txt

echo "2/4 Creating .env ..."
if [ ! -f .env ]; then
  cp .env.example .env
  # reuse the Groq key from Module 3 if it is there
  if [ -f ../module-3-rag/.env ]; then
    KEY=$(grep -E '^LLM_API_KEY=.+' ../module-3-rag/.env | head -1 | cut -d= -f2-)
    if [ -n "$KEY" ]; then
      sed -i "s|^LLM_API_KEY=.*|LLM_API_KEY=${KEY}|" .env
      echo "   copied LLM_API_KEY from module-3-rag/.env"
    fi
  fi
else
  echo "   .env already exists, not changed"
fi

echo "3/4 Building the vector database (PDFs -> chunks -> embeddings -> Qdrant) ..."
python -m urpaq_rag.ingest

echo "4/4 Checking the LLM ..."
python -m urpaq_rag.llm_client || echo "   LLM check failed: put your Groq key into module-4-advanced-rag/.env (LLM_API_KEY=...)"

echo
echo "Done. Next:"
echo "  cd module-4-advanced-rag"
echo "  python -m urpaq_rag.benchmark --label \"Run 1: baseline and all iterations\""
