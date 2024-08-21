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
        """
        try:
            params = tx.decode("utf-8").split("=") 
        except Exception as e:
            return ResponseCheckTx(code=ErrorCode, log=f"Exception: {e}")
        
        if params[0] not in['RegisterType','ICCreAReg','TransferICs','TransferConfirmation','Report']:
            return ResponseCheckTx(code=ErrorCode, log=f"Invalid Flag")
        return ResponseCheckTx(code=OkCode)

    def RegisterType(owner,role,device_type):
        if device_type in self.device_types:
            return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is already registered.")
        else:
            self.device_types.append(device_type)
            return ResponseDeliverTx(code=OkCode)
    
    def ICCreAReg(owner,role,device_type,device_ID):
        if device_type not in self.device_types:
            return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is not registered.")
        if device_ID not in self.device.keys():
            self.device[device_ID] = {
                "deviceID" : device_ID,
                "device_type" : device_type,
                "transferStatus" : 'NOT_IN_TRANSFER',
                "transferTo" : "",
                "owner" : owner,
                "trace" : [owner]
            }
            return ResponseDeliverTx(code=OkCode)

    def TransferICs(owner,role,device_ID,new_owner):
        if self.device[device_ID]["owner"] != owner :
            return ResponseDeliverTx(code=ErrorCode, log=f"You are not the owner.")
        if self.device[device_ID]["transferStatus"] != 'NOT_IN_TRANSFER':
            return ResponseDeliverTx(code=ErrorCode, log=f"Device is already in transfer.")
        else:
            self.device[device_ID]["transferTo"] = new_owner
            self.device[device_ID]["transferStatus"] = 'IN_TRANSFER'
            return ResponseDeliverTx(code=OkCode)
    
    def TransferConfirmation(owner,role,device_ID):
        if self.device[device_ID]["transferStatus"] != 'IN_TRANSFER':
            return ResponseDeliverTx(code=ErrorCode, log=f"Device is not in transfer.")
        if self.device[device_ID]["transferTo"] != owner:
            return ResponseDeliverTx(code=ErrorCode, log=f"You cannot receive this device")
        else:  
            self.device[device_ID]["transferStatus"] = 'NOT_IN_TRANSFER'
            self.device[device_ID]["owner"] = owner
            self.device[device_ID]["transferTo"] = ""
            self.device[device_ID]["trace"].append(owner)
            return ResponseDeliverTx(code=OkCode)
    
    def RewardReputation(owner,role,device_ID):
        first_price = 100
        markup = 1.15
        #assuming 100 unit transactions all over, base repuation is 0
        if self.device[device_ID]["owner"] != owner:
            return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
        org_name = self.device[device_ID]["owner"]
        for i,org in enumerate(self.device[device_ID]["trace"][:-1]):
            if org not in self.reputation_scores:
                self.reputation_scores[org] = 0
            self.reputation_scores[org] += first_price*1.15**i
            return ResponseDeliverTx(code=OkCode)    

    def PunishReputation(owner,role,device_ID):
        m = 0.5
        d = 2
        if self.device[device_ID]["owner"] != owner:
            return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
        org_name = self.device[device_ID]["owner"]
        for i, org in enumerate(self.device[device_ID]["trace"][:-1]):
            if org not in self.reputation_scores:
                self.reputation_scores[org] = 0
            if i == 0:
                self.reputation_scores[org] /= m
            else:
                self.reputation_scores[org] /= (m/d**i)
            return ResponseDeliverTx(code=OkCode)    

    def deliver_tx(self, tx: bytes) -> ResponseDeliverTx:
        check_tx_response = self.check_tx(tx)
        if check_tx_response.code == OkCode:
            params = tx.decode("utf-8").split("=")
            owner,role,device_type = params[1],params[2],params[3]
            if params[0] == 'RegisterType':
                if device_type in self.device_types:
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is already registered.")
                else:
                    self.device_types.append(device_type)
                    return ResponseDeliverTx(code=OkCode)
                
            elif params[0]  == 'ICCreAReg':
                owner,role,device_type,device_ID = params[1],params[2],params[3],params[4]
                if device_type not in self.device_types:
                    return ResponseDeliverTx(code=ErrorCode, log=f"Device Type is not registered.")
                elif role not in ['manufacturer']:
                    return ResponseDeliverTx(code=ErrorCode, log=f"You don't have permission to perform this action.")
                elif device_ID not in self.device.keys():
                    self.device[device_ID] = {
                        "deviceID" : device_ID,
                        "device_type" : device_type,
                        "transferStatus" : 'NOT_IN_TRANSFER',
                        "transferTo" : "",
                        "owner" : owner,
                        "trace" : [owner]
                    }
                return ResponseDeliverTx(code=OkCode)
    
            elif params[0]  == 'TransferICs':
                owner,role,n,device_IDs,new_owner = params[1],params[2],params[3],params[4],params[5]
                print("deviceid",device_IDs)
                device_ID_array = device_IDs.split('|')
                print("device_ID_array ",device_ID_array)
                for device_ID in device_ID_array:
                    if self.device[device_ID]["owner"] != owner :
                        return ResponseDeliverTx(code=ErrorCode, log=f"You are not the owner.")
                    if self.device[device_ID]["transferStatus"] != 'NOT_IN_TRANSFER':
                        return ResponseDeliverTx(code=ErrorCode, log=f"Device is already in transfer.")
                    else:
                        self.device[device_ID]["transferTo"] = new_owner
                        self.device[device_ID]["transferStatus"] = 'IN_TRANSFER'
                return ResponseDeliverTx(code=OkCode)

            elif params[0]  == 'TransferConfirmation':
                owner,role,n,device_IDs = params[1],params[2],params[3],params[4]
                device_ID_array = device_IDs.split('|')
                for device_ID in device_ID_array:
                    if self.device[device_ID]["transferStatus"] != 'IN_TRANSFER':
                        return ResponseDeliverTx(code=ErrorCode, log=f"Device is not in transfer.")
                    if self.device[device_ID]["transferTo"] != owner:
                        return ResponseDeliverTx(code=ErrorCode, log=f"You cannot receive this device")
                    else:  
                        self.device[device_ID]["transferStatus"] = 'NOT_IN_TRANSFER'
                        self.device[device_ID]["owner"] = owner
                        self.device[device_ID]["transferTo"] = ""
                        self.device[device_ID]["trace"].append(owner)
                return ResponseDeliverTx(code=OkCode)
            
            elif params[0]  == 'Report': #required chipID
                if params[1] == '0':
                    owner,role,device_ID = params[2],params[3],params[4]
                    first_price = 100
                    markup = 1.15
                    #assuming 100 unit transactions all over, base repuation is 0
                    if self.device[device_ID]["owner"] != owner:
                        return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
                    org_name = self.device[device_ID]["owner"]
                    for i,org in enumerate(self.device[device_ID]["trace"][:-1]):
                        if org not in self.reputation_scores:
                            self.reputation_scores[org] = 0
                        self.reputation_scores[org] += first_price*1.15**i
                    return ResponseDeliverTx(code=OkCode) 
                elif params[1] == '1':
                    owner,role,device_ID = params[2],params[3],params[4]
                    m = 0.5
                    d = 2
                    if self.device[device_ID]["owner"] != owner:
                        return ResponseDeliverTx(code=ErrorCode, log=f"You don't own this device.")
                    org_name = self.device[device_ID]["owner"]
                    for i, org in enumerate(self.device[device_ID]["trace"][:-1]):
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
        # print("req_query",req.data)
        reqs = req.data.decode("utf-8").split('=')
        print("req_query",req.data)
        if reqs[0] == "Verify":
            key: str = reqs[1]
            if key not in self.device.keys():
                return ResponseQuery(
                code=ErrorCode, log = 'Device is not registered on the chain'
            )
            value = json.dumps(self.device[reqs[1]]).encode("utf-8")
            return ResponseQuery(
                code=OkCode, value=value
            )
        elif reqs[0] == "reputation_query":
            key: str = reqs[1]
            value = json.dumps(self.reputation_scores[reqs[1]]).encode("utf-8")
            return ResponseQuery(
                code=OkCode, value=value
            )

    def commit(self) -> ResponseCommit:
        """Persist the application state"""
        json_str = json.dumps({"device_types": self.device_types, "device": self.device, "reputation_scores":self.reputation_scores}, indent=4)
        thisdir.joinpath("state.json").write_text(json_str)
        return ResponseCommit(data=sha256(json_str.encode("utf-8")).digest())


def main():
    app = ABCIServer(app=AssetTransfer())
    app.run()


if __name__ == "__main__":
    main()