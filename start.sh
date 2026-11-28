#!/usr/bin/env bash
set -e

mkdir -p storage/bundles storage/reports

# Start FastAPI backend in background
uvicorn backend.main:app --host 127.0.0.1 --port 8000 &

# Wait until FastAPI health/docs endpoint is ready
echo "Waiting for FastAPI + Florence-2 VLM warmup..."
until curl -s http://127.0.0.1:8000/docs > /dev/null; do
  sleep 2
done

# Start Streamlit on port 7860 (Hugging Face Spaces default port)
exec streamlit run ui/app.py --server.port 7860 --server.address 0.0.0.0 --server.headless true