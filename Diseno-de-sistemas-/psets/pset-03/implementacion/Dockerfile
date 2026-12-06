FROM python:3.12-slim

WORKDIR /app
COPY dominio/ dominio/
COPY casos_de_uso/ casos_de_uso/
COPY adaptadores/ adaptadores/
COPY simulacion.py .

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8

CMD ["python", "simulacion.py"]