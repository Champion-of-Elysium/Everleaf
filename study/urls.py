from django.urls import path
from django.views.i18n import set_language
from planner import views

urlpatterns = [
    path("language/", set_language, name="set_language"),
    path("", views.dashboard, name="dashboard"),
    path("subjects/", views.subjects, name="subjects"),
    path("library/", views.library, name="library"),
    path("tasks/save/", views.save_task, name="save_task"),
    path("tasks/<int:pk>/<str:action>/", views.task_action, name="task_action"),
    path("timer/start/", views.start_timer, name="start_timer"),
    path("timer/<int:pk>/stop/", views.stop_timer, name="stop_timer"),
    path("videos/add/", views.add_videos, name="add_videos"),
    path("videos/<int:pk>/delete/", views.delete_video, name="delete_video"),
]

