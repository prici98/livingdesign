FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Utilisateur non-root pour reduire la surface d'attaque en conteneur
RUN useradd --create-home --shell /bin/bash appuser

RUN pip install --no-cache-dir \
    "streamlit>=1.42" \
    "httpx>=0.28"

COPY services/dashboard-ui/streamlit_app.py ./streamlit_app.py
COPY services/dashboard-ui/app ./app

USER appuser

EXPOSE 8501

CMD ["streamlit", "run", "streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
