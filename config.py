import os

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URI",
        "mysql+pymysql://root:@localhost:3307/TLC_db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
