import base64
import requests
from datetime import datetime
from django.conf import settings

class HospitalMpesaClient:
    """Dynamically uses each hospital's own Daraja credentials."""

    def __init__(self, hospital):
        self.hospital = hospital
        self.base_url = (
            "https://safaricom.co.ke"
            if settings.DEBUG
            else "https://safaricom.co.ke"
        )

    def get_access_token(self) -> str:
        url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"
        response = requests.get(
            url,
            auth=(self.hospital.mpesa_consumer_key, self.hospital.mpesa_consumer_secret),
            timeout=15
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def trigger_stk_push(self, phone:str, amount:int, account_ref:str, calllback_url:str) -> dict:
        token = self.get_access_token()
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        shortcode = self.hospital.paybill_or_till
        raw_password = f"{shortcode}{self.hospital.mpesa_passkey}{timestamp}"
        password = base64.b64decode(raw_password.encode()).decode()

        # Daraja expects 2547xxxxxxxxx without '+'
        formatted_phone = phone.replace("+", "")

        payload = {
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": int(amount),
            "PartyA": formatted_phone,
            "PartyB": shortcode,
            "PhoneNumber": formatted_phone,
            "CallBackURL": calllback_url,
            "AccountReference": account_ref, # e.g, INV-849201
            "TransactionDesc": f"Hospital Bill {account_ref}",
        }
        headers = {"Authorization": f"Bearer {token}"}
        response = requests.post(
            f"{self.base_url}/mpesa/stkpush/processrequest",
            json=payload,
            headers=headers,
            timeout=15
        )
        return response.json()