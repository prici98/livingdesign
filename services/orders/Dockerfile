FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Utilisateur non-root pour reduire la surface d'attaque en conteneur
RUN useradd --create-home --shell /bin/bash appuser

COPY libs/livingdesign_commons ./libs/livingdesign_commons
RUN pip install --no-cache-dir \
    ./libs/livingdesign_commons \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.32" \
    "pydantic-settings>=2.6" \
    "psycopg[binary]>=3.2" \
    "httpx>=0.28" \
    "confluent-kafka>=2.16"

COPY services/orders/app ./app

USER appuser

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
