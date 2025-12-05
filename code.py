import boto3
import pandas as pd
import configparser as cp
from io import StringIO
from datetime import datetime
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

var_today = datetime.today().strftime("%Y%m%d")
var_today2 = datetime.today().strftime("%Y-%m-%d")
var_bucket_name = 'namastey-kart-01'
var_path_incoming = f"incoming-files/{var_today}/"
var_path_success = f"success_files/{var_today}/"
var_path_reject = f"reject_files/{var_today}/" 
var_path_error_records = f"reject_files/{var_today}/error_records/" 
var_path_product_master = f"ref/product_master.csv"
var_reason = 'rejection_reason'
var_filecount = 0
var_successcount = 0
var_failurecount = 0


# Load config
config = cp.ConfigParser()
config.read("config.ini")

aws_access_key = config["aws"]["aws_access_key_id"]
aws_secret_key = config["aws"]["aws_secret_access_key"]
region = config["aws"]["region"]

sender = config["gmail"]["sender"]
receiver = config["gmail"]["receiver"]
app_password = config["gmail"]["app_password"]


# Create session
session = boto3.Session(
    aws_access_key_id=aws_access_key,
    aws_secret_access_key=aws_secret_key,
    region_name=region
)


def move(df_src,filename):
    s3 = session.client("s3")
    csv_buffer = StringIO()
    if var_flag == 0:
        df_src.to_csv(csv_buffer, index=False)
        s3.put_object(Bucket=var_bucket_name, Key=var_path_success + f"{filename}", Body=csv_buffer.getvalue())
        print("File moved to Success folder")
        global var_successcount
        var_successcount += 1
    else:
        df_error.to_csv(csv_buffer, index=False)
        s3.put_object(Bucket=var_bucket_name, Key=var_path_error_records + f"error_{filename}", Body=csv_buffer.getvalue())
        print("Error file created in Error Records folder")

        global var_failurecount
        var_failurecount += 1

        csv_buffer = StringIO()
        df_src.to_csv(csv_buffer, index=False)
        s3.put_object(Bucket=var_bucket_name, Key=var_path_reject + f"{filename}", Body=csv_buffer.getvalue())
        print("File moved to Reject folder")


# def error_records(df_invalid):
#     df_error.append(df_invalid)
#     print(df_error)

def load_errors(df_invalid):
    global df_error
    global var_flag
    var_flag = 1
    for order_id in df_invalid['order_id']:
        if order_id in df_error['order_id'].values:
            new_reason = (df_error.loc[df_error['order_id'] == order_id, var_reason].values[0] + "; "+ df_invalid.loc[df_invalid['order_id'] == order_id, var_reason].values[0])
            df_error.loc[df_error['order_id'] == order_id, var_reason] = new_reason

        else:
            df_error = pd.concat([df_error, df_invalid[df_invalid['order_id'] == order_id]], ignore_index=True)


def dq_product_id(df_src,reason):
    df_invalid = df_src[~df_src['product_id'].isin(df_ref['product_id'])].copy()
    if not df_invalid.empty:
        # reason = 'Invalid Product ID'
        df_invalid.loc[:,var_reason] = reason
        load_errors(df_invalid)

def dq_price(df_src,reason):
    df_merged = pd.merge(df_src,df_ref[['product_id','price']],on = 'product_id',how = 'left')
    df_invalid = df_merged[df_merged['price'] * df_merged['quantity'] != df_merged['sales']].copy()
    if not df_invalid.empty:
        df_invalid.loc[:,var_reason] = reason
        load_errors(df_invalid.drop(columns=["price"]))

def dq_order_date(df_src,reason):
    df_invalid = df_src[df_src['order_date'] > var_today].copy()
    if not df_invalid.empty:
        df_invalid.loc[:,var_reason] = reason
        load_errors(df_invalid)

def dq_null(df_src,reason):
    df_invalid = df_src[df_src.isnull().any(axis=1)].copy()
    if not df_invalid.empty:
        df_invalid.loc[:,var_reason] = reason
        load_errors(df_invalid)

def dq_city(df_src,reason):
    df_invalid = df_src[~df_src['city'].str.lower().isin(['mumbai','bangalore'])].copy()
    if not df_invalid.empty:
        df_invalid.loc[:,var_reason] = reason
        load_errors(df_invalid)


# S3 client
s3 = session.client("s3")
var_dq_checks = {
    'dq_product_id': {
        'function': dq_product_id,
        'description': 'Check for valid product IDs',
        'rejection_reason': 'Invalid Product ID'
    },
    'dq_price': {
        'function': dq_price,
        'description': 'Check for correct sales amount',
        'rejection_reason': 'Incorrect Sales Amount'
    },
    'dq_order_date': {
        'function': dq_order_date,
        'description': 'Check for future order dates',
        'rejection_reason': 'Future Order Date'
    },
    'dq_null': {
        'function': dq_null,
        'description': 'Check for null values',
        'rejection_reason': 'Null Values Present'
    },
    'dq_city': {    
        'function': dq_city,
        'description': 'Check for valid cities',
        'rejection_reason': 'Invalid City'
    }
}

product_master = s3.get_object(Bucket=var_bucket_name, Key=var_path_product_master)
product_master_data = product_master["Body"].read().decode("utf-8")
df_ref = pd.read_csv(StringIO(product_master_data))
# print(df_ref.head())


response = s3.list_objects_v2(Bucket=var_bucket_name, Prefix=var_path_incoming)
for item in response.get("Contents", []):
    key = item["Key"]
    # Skip folder keys (like incoming/)
    if key.endswith(".csv"):
        var_flag = 0
        filename = key.split("/")[-1]
        var_filecount += 1
        print("Processing:", key)

        obj = s3.get_object(Bucket=var_bucket_name, Key=key)
        data = obj["Body"].read().decode("utf-8")
        df_src = pd.read_csv(StringIO(data))
        df_error = df_src[0:0].copy()  # Empty DataFrame with same columns

        for key,value in var_dq_checks.items():
            value['function'](df_src,value['rejection_reason'])
        #print(df_error)
        move(df_src,filename)

subject = f"validation email {var_today2}"
if var_filecount > 0: 
    body = f'''
    Total {var_filecount} incoming files processed.
    {var_successcount} files passed validation.
    {var_failurecount} files failed validation.

    With Kind Regards
    Keshav Singla
    '''
else:
    body = f'''
    No incoming files found for {var_today2}.

    With Kind Regards
    Keshav Singla
    '''

msg = MIMEMultipart()
msg["From"] = sender
msg["To"] = receiver
msg["Subject"] = subject
msg.attach(MIMEText(body, "plain"))

server = smtplib.SMTP("smtp.gmail.com", 587)
server.starttls()
server.login(sender, app_password)
server.sendmail(sender, receiver, msg.as_string())
server.quit()

print("Email sent successfully!")