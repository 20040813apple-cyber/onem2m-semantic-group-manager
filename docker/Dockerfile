FROM eclipse-temurin:8-jre
WORKDIR /om2m
COPY om2m-product/ /om2m/
RUN chmod +x /om2m/start.sh
EXPOSE 8080
CMD ["sh", "start.sh"]
