from app.core.celery_app import celery_app
from app.core.email import send_invite_email


@celery_app.task(
    name="classes.send_invite",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_invite_task(email: str, class_name: str, teacher_name: str, token: str) -> None:
    send_invite_email(email, class_name, teacher_name, token)
