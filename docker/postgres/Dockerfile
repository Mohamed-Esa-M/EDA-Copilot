FROM postgres:16

# Install dependencies for pgAdmin and supervisord
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    supervisor \
    && rm -rf /var/lib/apt/lists/*

# Install pgAdmin4, bypassing PEP 668 restrictions (FIXED: pgadmin4 not pgladmin4)
RUN pip3 install --no-cache-dir pgadmin4 --break-system-packages

# Create directories for pgAdmin and supervisord
RUN mkdir -p /var/lib/pgadmin /var/log/pgadmin /etc/supervisor/conf.d

# Create pgAdmin working directory and set permissions
RUN mkdir -p /var/lib/pgadmin4 && \
    chmod 777 /var/lib/pgadmin4 && \
    mkdir -p /var/log/pgadmin4 && \
    chmod 777 /var/log/pgadmin4

# Create pgAdmin startup script (FIXED: pgadmin4 not pgladmin4)
RUN echo '#!/bin/bash' > /usr/local/bin/start-pgadmin.sh && \
    echo 'export PGADMIN_CONFIG_SERVER_MODE=False' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'export PGADMIN_LISTEN_ADDRESS=0.0.0.0' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'export PGADMIN_LISTEN_PORT=5050' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'export PGADMIN_DEFAULT_EMAIL=${PGADMIN_DEFAULT_EMAIL}' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'export PGADMIN_DEFAULT_PASSWORD=${PGADMIN_DEFAULT_PASSWORD}' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'mkdir -p /var/lib/pgadmin4' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'cd /var/lib/pgadmin4' >> /usr/local/bin/start-pgadmin.sh && \
    echo 'pgadmin4' >> /usr/local/bin/start-pgadmin.sh && \
    chmod +x /usr/local/bin/start-pgadmin.sh

# Copy supervisord configuration
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf

# Expose ports for PostgreSQL and pgAdmin
EXPOSE 5432 5050

# Set up supervisord as the entrypoint
CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
