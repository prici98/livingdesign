FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Utilisateur non-root pour reduire la surface d'attaque en conteneur
RUN useradd --create-home --shell /bin/bash appuser

COPY libs/livingdesign_commons ./libs/livingdesign_commons
RUN pip install --no-cache-dir \
    ./libs/livingdesign_commons \
    "strawberry-graphql[fastapi]>=0.250" \
    "uvicorn[standard]>=0.32" \
    "pymongo>=4.8"

COPY services/catalog/app ./app

USER appuser

EXPOSE 8004

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]
