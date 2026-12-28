# 多阶段构建：maven 仅构建层不对外暴露；运行时用 eclipse-temurin JRE 17（非 root）
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /build
COPY pom.xml .
RUN mvn -q -DskipTests -B dependency:go-offline
COPY src ./src
RUN mvn -q -DskipTests -B package

FROM eclipse-temurin:17-jre-jammy
WORKDIR /app
RUN useradd -r -u 10001 appuser && mkdir -p /app/data/assets /app/data/firmware /app/data/logs && chown -R appuser:appuser /app
COPY --from=build /build/target/device-bridge-service.jar /app/app.jar
USER appuser
EXPOSE 8098
ENV JAVA_OPTS="-Xms256m -Xmx768m -XX:+UseG1GC"
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]