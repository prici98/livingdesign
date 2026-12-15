FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Utilisateur non-root pour reduire la surface d'attaque en conteneur
RUN useradd --create-home --shell /bin/bash appuser

RUN pip install --no-cache-dir \
    "streamlit>=1.42" \
    "httpx>=0.28"

COPY services/storefront/streamlit_app.py ./streamlit_app.py
COPY services/storefront/app ./app

USER appuser

EXPOSE 8502

CMD ["streamlit", "run", "streamlit_app.py", "--server.port=8502", "--server.address=0.0.0.0", "--server.headless=true"]
