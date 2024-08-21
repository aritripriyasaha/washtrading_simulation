import argparse 
import requests
from base64 import b64decode
from datetime import datetime 
import urllib.parse
import time


parameters = [
    "RegisterType=Manufacturer1=manufacturer=Memory",
    "ICCreAReg=Manufacturer1=manufacturer=Memory=ID1",
    "ICCreAReg=Manufacturer1=manufacturer=Memory=ID2",
    "ICCreAReg=Manufacturer1=manufacturer=Memory=ID3",
    "TransferICs=Manufacturer1=manufacturer=3=ID1|ID2|ID3=Distributor1",
    "TransferConfirmation=Distributor1=distributor=3=ID1|ID2|ID3",
    "TransferICs=Distributor1=distributor=1=ID1=Distributor2",
    "TransferConfirmation=Distributor2=distributor=1=ID1",
    "TransferICs=Distributor2=distributor=1=ID1=SI1",
    "TransferConfirmation=SI1=systemintegrator=1=ID1",
    "Report=0=SI1=systemintegrator=ID1"
    ]

def send_tx():
    url = 'http://localhost:26657/broadcast_tx_commit'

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

parameters_query = [
    "Verify=ID1",
    "reputation_query=Manufacturer1"
    ]

def get_tx():
    url_query = "http://localhost:26657/abci_query"
    for param in parameters_query:
        try:
            full_url = f'{url_query}?data="{param}"'
            print("fullurl",full_url)
            response = requests.get(full_url)
            print("response", response.text)
            if response.status_code != 200:
                print("Error:", response.text)
            res_json = response.json()["result"]
            print("resjson",res_json)
            value = b64decode(res_json["response"]["value"].encode("utf-8")).decode("utf-8")
            print(value)
        except Exception as e:
            print(f"Exception occurred: {str(e)}")
        time.sleep(1)

send_tx()
get_tx()