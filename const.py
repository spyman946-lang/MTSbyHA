"""Constants for MTS Belarus integration."""

DOMAIN = "mts_by"

CONF_PHONE = "phone"
CONF_PASSWORD = "password"
CONF_ACCOUNT_TYPE = "account_type"
CONF_MONITORED_PHONE = "monitored_phone"
CONF_ACCOUNT_NAME = "account_name"

ACCOUNT_TYPE_PDA = "pda"
ACCOUNT_TYPE_CORPORATE = "corporate"
ACCOUNT_TYPE_ORDINARY = "ordinary"
ACCOUNT_TYPE_AUTO = "auto"

DEFAULT_SCAN_INTERVAL = 900

BASE_URL_PDA = "https://ihelper.mts.by/SelfCarePda/"
BASE_URL_CORPORATE = "https://ihelper.mts.by/SelfCareCorporate/"
BASE_URL_ORDINARY = "https://ihelper.mts.by/SelfCare/"

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)

SENSOR_BALANCE = "balance"
SENSOR_BONUS = "bonus"
SENSOR_TRAFFIC = "traffic_remaining"
SENSOR_TRAFFIC_NIGHT = "traffic_night_remaining"
SENSOR_MINUTES = "minutes_remaining"
SENSOR_SMS = "sms_remaining"
SENSOR_DEBT = "debt"
SENSOR_MONTHLY_SPEND = "monthly_spend"
SENSOR_MONTHLY_FEE = "monthly_fee"
SENSOR_CREDIT = "credit_limit"
SENSOR_TARIFF = "tariff"
