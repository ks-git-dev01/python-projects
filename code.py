import boto3
import configparser
from datetime import datetime

var_today = datetime.today().strftime("%Y%m%d")
var_bucket_name = 'namastey-kart-01'
var_path_incoming = f"incoming-files/{var_today}"
var_path_success = f"success_files/{var_today}"
var_path_reject = f"reject_files/{var_today}" 
var_path_product_master = f"ref/product_master.csv"


# Load config
config = configparser.ConfigParser()
config.read("config.ini")

aws_access_key = config["aws"]["aws_access_key_id"]
aws_secret_key = config["aws"]["aws_secret_access_key"]
region = config["aws"]["region"]

# Create session
session = boto3.Session(
    aws_access_key_id=aws_access_key,
    aws_secret_access_key=aws_secret_key,
    region_name=region
)

# S3 client
s3 = session.client("s3")

product_master = s3.get_object(Bucket=var_bucket_name, Key=var_path_product_master)
product_master_data = product_master["Body"].read().decode("utf-8")

response = s3.list_objects_v2(Bucket=var_bucket_name, Prefix=var_path_incoming)
for item in response.get("Contents", []):
    key = item["Key"]

    # Skip folder keys (like incoming/)
    if key.endswith(".csv"):
        print("Processing:", key)
        obj = s3.get_object(Bucket=var_bucket_name, Key=key)
        data = obj["Body"].read().decode("utf-8")
