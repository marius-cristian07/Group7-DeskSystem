FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY DeskSystemPROJECT/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY DeskSystemPROJECT ./DeskSystemPROJECT
CMD ["uvicorn", "DeskSystemPROJECT.main:app", "--host", "0.0.0.0", "--port", "8000"]
