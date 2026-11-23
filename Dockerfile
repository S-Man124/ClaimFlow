FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt requirements-gcp.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-gcp.txt
COPY app ./app
COPY data/ClaimFlow_Synthetic_Claims.xlsx ./data/ClaimFlow_Synthetic_Claims.xlsx
ENV PORT=8080
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
