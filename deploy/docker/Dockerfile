# Dockerfile para ERIS
# Uso: docker build -t eris:4.0.1 .

FROM python:3.14-slim

WORKDIR /app

# Instalar dependencias del sistema
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    make \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Crear usuario no root
RUN useradd -m -s /bin/bash eris

# Copiar archivos de requerimientos
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar código de la aplicación
COPY . .

# Cambiar a usuario no root
USER eris

# Exponer puertos
EXPOSE 8080 8765 8888 8766

# Comando de inicio
CMD ["python", "main.py"]
