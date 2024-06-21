"""
Simple counting app.  It only accepts values sent to it in correct order.  The
state maintains the current count. For example, if starting at state 0, sending:
-> 0x01 = OK!
-> 0x03 = Will fail! (expects 2)

To run it:
- make a clean new directory for tendermint
- start this server: python counter.py
- start tendermint: tendermint --home "YOUR DIR HERE" node
- The send transactions to the app:


curl http://localhost:26657/broadcast_tx_commit?tx=0x01
curl http://localhost:26657/broadcast_tx_commit?tx=0x02
...

To see the latest count:
curl http://localhost:26657/abci_query

The way the app state is structured, you can also see the current state value
in the tendermint console output (see app_hash).
"""
import struct
from datetime import datetime
from tendermint.abci.types_pb2 import (  
    ResponseInfo,
    ResponseInitChain,
    ResponseCheckTx,
    ResponseDeliverTx,
    ResponseQuery,
    ResponseCommit,
)

from abci.server import ABCIServer
from abci.application import BaseApplication, OkCode, ErrorCode 

import json 
import requests
import pathlib 
from hashlib import sha256

thisdir = pathlib.Path(__file__).resolve().parent
def encode_number(value):
    return struct.pack(">I", value)


def decode_number(raw):
    return int.from_bytes(raw, byteorder="big")


class AssetTransfer(BaseApplication):
    def info(self, req) -> ResponseInfo:
        """Returns info on applciation"""
        r = ResponseInfo()
        r.version = req.version
        r.last_block_height = 0
        r.last_block_app_hash = b""
        return r

    def init_chain(self, req) -> ResponseInitChain:
        """Initializes Application"""
        self.device_types = []
        self.device = {}
        self.reputation_scores = {}
        return ResponseInitChain()

    def check_tx(self, tx: bytes) -> ResponseCheckTx:
        """Validate transactions before entry into the mempool

        Optional method for performing basic checks on a transaction.
        This method is optional, since it's not actually used in consensus.
        This method should only perform basic checks like formatting, signature, etc. 
        These checks should also be re-performed in deliver_tx.
        This method should not modify application state.
        """
        try:
            F, device_type, device_ID, current_owner, transfer_owner = tx.decode("utf-8").split("=") #currentowner comes from "config/certs" of users
        except Exception as e:
            return ResponseCheckTx(code=ErrorCode, log=f"Exception: {e}")
        
        if F != "0" and F != "1" and F != "device_transfer" and F != "ownership_confirm" and F != "reward" and F != "punish":
            return ResponseCheckTx(code=ErrorCode, log=f"Invalid Flag")
        return ResponseCheckTx(code=OkCode)


    def deliver_tx(self, tx: bytes) -> ResponseDeliverTx:
        """Validate transactions to be committed to blockchain

        Perform all checks, verify transaction is valid, and modify 
        applciation state.
        """
        check_tx_response = self.check_tx(tx)
        if check_tx_response.code == OkCode:
            F, device_type, device_ID, current_owner, transfer_owner = tx.decode("utf-8").split("=")
            if F == '0':
                if device_type in self.device_types:
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is already registered.")
                else:
                    self.device_types.append(device_type)
                    return ResponseDeliverTx(code=OkCode)

            if F == '1':
                if device_type not in self.device_types:
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is not registered.")
                if device_ID not in self.device.keys():
                    self.device[device_ID] = {
                        "deviceID" : device_ID,
                        "device_type" : device_type,
                        "transferStatus" : 'NOT_IN_TRANSFER',
                        "transferTo" : "",
                        "owner" : current_owner,
                        "trace" : [current_owner]
                    }

            if F == 'device_transfer':
                if self.device[device_ID]["owner"] != current_owner :
                    return ResponseDeliverTx(code=ErrorCode, log=f"You are not the owner.")
                if self.device[device_ID]["transferStatus"] != 'NOT_IN_TRANSFER':
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device is already in transfer.")
                else:
                    self.device[device_ID]["transferTo"] = transfer_owner
                    self.device[device_ID]["transferStatus"] = 'IN_TRANSFER'

            if F == 'ownership_confirm':
                if self.device[device_ID]["transferStatus"] != 'IN_TRANSFER':
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device is not in transfer.")
                if self.device[device_ID]["transferTo"] != current_owner:
                    return ResponseDeliverTx(code=ErrorCode, log=f"You cannot receive this device")
                else:  
                    self.device[device_ID]["transferStatus"] = 'NOT_IN_TRANSFER'
                    self.device[device_ID]["owner"] = current_owner
                    self.device[device_ID]["transferTo"] = ""
                    self.device[device_ID]["trace"].append(current_owner)
            
            if F == 'reward': #required chipID
                #assuming 100 unit transactions all over, base repuation is 0
                if self.device[device_ID]["owner"] != current_owner:
                    return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
                org_name = self.device[device_ID]["owner"]
                for org in self.device[device_ID]["trace"]:
                    if org not in self.reputation_scores:
                        self.reputation_scores[org] = 0
                    self.reputation_scores[org] += 100
            
            if F == 'punish': #required chipID
                #assuming m=10 and d=2. d shouldn't exceed m as then reputation will increase in penalty
                m = 10
                d = 2
                if self.device[device_ID]["owner"] != current_owner:
                    return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
                org_name = self.device[device_ID]["owner"]
                for i, org in enumerate(self.device[device_ID]["trace"]):
                    if org not in self.reputation_scores:
                        self.reputation_scores[org] = 0
                    if i == 0:
                        self.reputation_scores[org] /= m
                    else:
                        self.reputation_scores[org] /= (m/d**i)

        return ResponseDeliverTx(code=OkCode)    
            

    def query(self, req) -> ResponseQuery:
        """Return piece of application state 
        
        In this implementation, the query returns the current value for a 
        specified key or N/A if the key does not exist
        """
        print("req_query",req.data)
        key: str = req.data.decode("utf-8")
        value = json.dumps(self.device[key]).encode("utf-8")
        return ResponseQuery(
            code=OkCode, value=value
        )

    def commit(self) -> ResponseCommit:
        """Persist the application state"""
        json_str = json.dumps({"device_types": self.device_types, "device": self.device, "reputation_score":self.reputation_scores}, indent=4)
        thisdir.joinpath("state.json").write_text(json_str)
        return ResponseCommit(data=sha256(json_str.encode("utf-8")).digest())


def main():
    app = ABCIServer(app=AssetTransfer())
    app.run()


if __name__ == "__main__":
    main()