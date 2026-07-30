import logging
from auctions.utils import (
    send_submission_email,
    send_submission_confirmation,
)
import requests

from django.conf import settings

logger = logging.getLogger(__name__)

HEADERS = {
    "Authorization": f"Bearer {settings.PLANFIX_TOKEN}",
}


def create_task(submission):
    response = requests.post(
        f"{settings.PLANFIX_URL}/task/",
        headers=HEADERS,
        json={
            "name": f"🖼 Новая заявка: {submission.name}",
            "description": f"""
Имя: {submission.name}

Телефон: {submission.phone}

Email: {submission.email}

Автор: {submission.author}

Название: {submission.title}

Размер: {submission.size}
""",

            # <<< ВОТ ЗДЕСЬ ДОБАВЛЯЕТСЯ ПРОЕКТ >>>
            "project": {
                "id": 91
            },

        },
        timeout=30,
    )

    print(response.status_code)
    print(response.text)

    response.raise_for_status()
    return response.json()["id"]

def upload_file(path):
    with open(path, "rb") as f:
        response = requests.post(
            f"{settings.PLANFIX_URL}/file/",
            headers={
                "Authorization": f"Bearer {settings.PLANFIX_TOKEN}",
            },
            params={
                "targetType": "task",
            },
            files={
                "file": f,
            },
            timeout=60,
        )

    print("UPLOAD:", response.status_code)
    print(response.text)

    response.raise_for_status()

    return response.json()["id"]

def attach_file(task_id, file_id):
    response = requests.post(
        f"{settings.PLANFIX_URL}/file/{file_id}/attach/task",
        headers=HEADERS,
        params={
            "id": task_id,
        },
        timeout=30,
    )

    print(response.status_code)
    print(response.text)

    response.raise_for_status()
def create_planfix_task(submission):

    try:

        task_id = create_task(submission)

        for image in submission.images.all():

            try:
                file_id = upload_file(image.image.path)
                attach_file(task_id, file_id)

            except Exception:
                logger.exception("Ошибка загрузки фотографии")

        send_submission_email(submission)
        send_submission_confirmation(submission)

        return task_id

    except Exception:
        logger.exception("Ошибка Planfix")
        return None