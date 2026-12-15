# Stop the previous Streamlit instance
pkill -INT -f 'streamlit run src/frontend/app.py' || true

# Wait for the process to stop
sleep 3

# Ensure RabbitMQ is running
docker compose up -d

# Restart Streamlit if port 8501 is available
if lsof -nP -iTCP:8501 -sTCP:LISTEN; then
    echo "Port 8501 is still occupied."
else
    PYTORCH_ENABLE_MPS_FALLBACK=1 LOG_FORMAT=JSON PYTHONPATH=. uv run streamlit run src/frontend/app.py --server.port=8501
fi