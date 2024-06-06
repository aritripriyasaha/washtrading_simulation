FROM python:3.12-alpine

EXPOSE 26658

WORKDIR /app

COPY requirements.txt /app
RUN pip3 install -r requirements.txt --no-cache-dir

COPY app.py /app

ENTRYPOINT ["python3"]
CMD ["app.py"]