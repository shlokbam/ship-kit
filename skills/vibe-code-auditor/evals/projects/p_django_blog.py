"""Small Django blog."""
NAME = "django-blog"
FILES = {
"requirements.txt": "django\nmarkdown\ngunicorn\n",
"README.md": """# Blog

A Django blog with markdown posts.

## Setup

```
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Set `DATABASE_URL` for Postgres.
""",
"LICENSE": "MIT License\n\nCopyright (c) 2026\n",
"manage.py": """import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "blog.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
""",
"blog/__init__.py": "",
"blog/settings.py": """from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "django-insecure-8f$2kq!m9x#v7w@r4t^y6u&i1o3p5a0s2d4f6g8h"
DEBUG = True
ALLOWED_HOSTS = ["*"]
INSTALLED_APPS = ["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
                  "django.contrib.messages", "django.contrib.staticfiles", "posts"]
ROOT_URLCONF = "blog.urls"
""",
"blog/urls.py": """from django.urls import path
from posts import views

urlpatterns = [
    path("", views.index),
    path("search/", views.search),
]
""",
"posts/__init__.py": "",
"posts/models.py": """from django.db import models


class Post(models.Model):
    title = models.CharField(max_length=200)
    body = models.TextField()
""",
"posts/views.py": """import markdown
from django.http import HttpResponse
from django.shortcuts import render
from .models import Post


def index(request):
    posts = Post.objects.all()
    return render(request, "index.html", {"posts": posts})


def search(request):
    q = request.GET.get("q", "")
    # TODO: validate the search input
    posts = Post.objects.raw(f"SELECT * FROM posts_post WHERE title LIKE '%{q}%'")
    return render(request, "index.html", {"posts": posts})


def render_post(post):
    return markdown.markdown(post.body)
""",
}
EXPECT = [
    ("SEC_HARDCODED_SECRET", "blog/settings.py"),
    ("SEC_DEBUG_ON", "blog/settings.py"),
    ("SEC_SQL_INJECTION", "posts/views.py"),
    ("CMP_TODO", "posts/views.py"),
    ("DEP_UNPINNED", "requirements.txt"),
    ("QLT_UNUSED_IMPORT", "posts/views.py"),
]
NOT_EXPECT = [("DEP_UNUSED", None), ("DOC_NO_SETUP", None), ("DOC_NO_LICENSE", None), ("DEP_UNDECLARED", None),
              ("DOC_NO_ENV_EXAMPLE", None)]
AUDIENCE = "real"
VERDICT = "not"
