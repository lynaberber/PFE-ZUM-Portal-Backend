FROM python:3.11.2-slim
WORKDIR /app
COPY ./ ./
RUN apt update && apt install git -y

EXPOSE 80



# This prevents Python from writing out pyc files
ENV PYTHONDONTWRITEBYTECODE 1

# This keeps Python from buffering stdin/stdout
ENV PYTHONUNBUFFERED 1

RUN pip install --upgrade pip --no-cache-dir

RUN pip install -r /app/requirements.txt --no-cache-dir
RUN pip install --upgrade boto3

# Start the application using Daphne
CMD ["daphne", "-b", "0.0.0.0", "-p", "80", "timesheet.asgi:application"]
