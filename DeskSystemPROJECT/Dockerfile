FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY DeskSystemPROJECT/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY DeskSystemPROJECT ./DeskSystemPROJECT
CMD ["sh", "-c", "alembic -c DeskSystemPROJECT/alembic.ini upgrade head && exec uvicorn DeskSystemPROJECT.main:app --host 0.0.0.0 --port 8000"]
