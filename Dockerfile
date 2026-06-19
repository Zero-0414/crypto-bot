FROM python:3.11-slim

WORKDIR /app

# Встановлення залежностей
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копіювання коду
COPY . .

# Render використовує PORT змінну
ENV PORT=8080

# Запускаємо main.py (запускає бота + health server паралельно)
CMD ["python", "main.py"]
