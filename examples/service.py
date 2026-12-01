@router.get("/ping")
def ping():
    return {"ready": 1}
