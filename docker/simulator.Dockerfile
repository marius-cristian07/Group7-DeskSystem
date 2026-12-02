FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SIM_ROOT=/sim
COPY wifi2ble-box-simulator/ /sim/
COPY docker/simulator_entry.py /opt/simulator_entry.py
ENTRYPOINT ["python", "/opt/simulator_entry.py"]
