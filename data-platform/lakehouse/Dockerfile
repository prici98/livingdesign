# Image du pipeline du lakehouse : Spark 3.5.8 officiel + Delta Lake + accès S3 + PostgreSQL.
FROM spark:3.5.8-java17-python3

USER root
ENV PIP_BREAK_SYSTEM_PACKAGES=1
# delta-spark : l'API Python de Delta (DeltaTable) ; pyyaml : lire catalog.yaml.
RUN pip install --no-cache-dir "delta-spark==3.3.2" "pyyaml==6.0.2"

WORKDIR /app
COPY transforms.py pipeline.py catalog.yaml /app/

# Bibliothèques Java téléchargées au démarrage (--packages) :
#   delta-spark   : le format Delta Lake (versions, MERGE, time travel)
#   hadoop-aws    : le connecteur S3 (s3a://), même version que le Hadoop inclus dans Spark 3.5
#   postgresql    : le pilote JDBC pour lire PostgreSQL et écrire les agrégats
ENTRYPOINT ["/opt/spark/bin/spark-submit", \
            "--conf", "spark.jars.ivy=/tmp/.ivy2", \
            "--packages", "io.delta:delta-spark_2.12:3.3.2,org.apache.hadoop:hadoop-aws:3.3.4,org.postgresql:postgresql:42.7.4", \
            "/app/pipeline.py"]
# Sans argument : toutes les étapes. Avec arguments : seulement celles-là (ex. "history").
CMD []
