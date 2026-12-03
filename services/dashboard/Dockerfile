FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Utilisateur non-root, comme les autres services
RUN useradd --create-home --shell /bin/bash appuser

# La bibliothèque partagée fournit require_role (contrôle des rôles).
COPY libs/livingdesign_commons ./libs/livingdesign_commons
RUN pip install --no-cache-dir \
    ./libs/livingdesign_commons \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.32" \
    "psycopg[binary]>=3.2" \
    "prometheus-client>=0.21" \
    "pyjwt>=2.9" \
    "bcrypt>=4.2"

COPY services/dashboard/app ./app

USER appuser

EXPOSE 8006

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006"]
