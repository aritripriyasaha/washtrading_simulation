import argparse 
import requests
from base64 import b64decode
from datetime import datetime 
import urllib.parse
import time


parameters = [
    "0=memory123=none=none=none",
    "1=memory123=DeviceID221=Manufacturer1=none",
    "device_transfer=none=DeviceID221=Manufacturer1=Distributor1",
    "ownership_confirm=none=DeviceID221=Distributor1=none",
    "device_transfer=none=DeviceID221=Distributor1=Distributor2",
    "ownership_confirm=none=DeviceID221=Distributor2=none",
    "device_transfer=none=DeviceID221=Distributor2=SystemIntegrator1",
    "ownership_confirm=none=DeviceID221=SystemIntegrator1=none",
    "reward=none=DeviceID221=SystemIntegrator1=none",
    "0=memory12=none=none=none", #new
    "1=memory12=DeviceID21=Manufacturer1=none",
    "device_transfer=none=DeviceID21=Manufacturer1=Distributor1",
    "ownership_confirm=none=DeviceID21=Distributor1=none",
    "device_transfer=none=DeviceID21=Distributor1=Distributor3",
    "ownership_confirm=none=DeviceID21=Distributor3=none",
    "device_transfer=none=DeviceID21=Distributor3=SystemIntegrator2",
    "ownership_confirm=none=DeviceID21=SystemIntegrator2=none",
    "reward=none=DeviceID21=SystemIntegrator2=none",
    "0=memory1=none=none=none", #new
    "1=memory1=DeviceID1=Manufacturer1=none",
    "device_transfer=none=DeviceID1=Manufacturer1=Distributor1",
    "ownership_confirm=none=DeviceID1=Distributor1=none",
    "device_transfer=none=DeviceID1=Distributor1=Distributor3",
    "ownership_confirm=none=DeviceID1=Distributor3=none",
    "device_transfer=none=DeviceID1=Distributor3=SystemIntegrator2",
    "ownership_confirm=none=DeviceID1=SystemIntegrator2=none",
    "punish=none=DeviceID1=SystemIntegrator2=none",
    ]

url = 'http://localhost:26891/broadcast_tx_commit'

for param in parameters:
    try:
        full_url = f'{url}?tx="{param}"'
        print("fullurl",full_url)
        response = requests.get(full_url)
        print("response", response.text)
        if response.status_code != 200:
            print("Error:", response.text)
    except Exception as e:
        print(f"Exception occurred: {str(e)}")
    time.sleep(1)

