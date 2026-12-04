# Image du job Spark Structured Streaming.
# Base : l'image officielle Spark 3.5.8 avec Java 17 et Python 3.
FROM spark:3.5.8-java17-python3

USER root
# psycopg : pour écrire les résultats dans PostgreSQL (schéma analytics).
# PIP_BREAK_SYSTEM_PACKAGES : autorise pip à installer dans le Python du système (image dédiée).
ENV PIP_BREAK_SYSTEM_PACKAGES=1
RUN pip install --no-cache-dir \
    "psycopg[binary]==3.2.3" \
    "prometheus-client==0.21.1" \
    "confluent-kafka==2.6.1"

WORKDIR /app
COPY streaming_job.py metrics.py /app/

# --packages télécharge au démarrage : le connecteur Kafka de Spark (même version que Spark),
# Delta Lake et le connecteur S3 (pour écrire les événements bruts dans la zone raw du lakehouse).
# spark.jars.ivy : dossier où les ranger.
CMD ["/opt/spark/bin/spark-submit", \
     "--conf", "spark.jars.ivy=/tmp/.ivy2", \
     "--packages", "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.8,io.delta:delta-spark_2.12:3.3.2,org.apache.hadoop:hadoop-aws:3.3.4", \
     "/app/streaming_job.py"]
