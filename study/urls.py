from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.i18n import set_language
from planner import library, views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="account.html", redirect_authenticated_user=True), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("setup/", views.setup, name="setup"),
    path("language/", set_language, name="set_language"),
    path("", views.dashboard, name="dashboard"),
    path("subjects/", views.subjects, name="subjects"),
    path("library/", library.index, name="library"),
    path("library/package/<int:pk>/", library.index, name="package"),
    path("library/<int:pk>/delete/", library.delete, name="delete_item"),
    path("library/<int:pk>/handout/", library.download, name="handout"),
    path("library/groups/<int:pk>/handout/", library.download, {"group": True}, name="group_handout"),
    path("tasks/save/", views.save_task, name="save_task"),
    path("tasks/<int:pk>/<str:action>/", views.task_action, name="task_action"),
    path("timer/start/", views.start_timer, name="start_timer"),
    path("timer/<int:pk>/stop/", views.stop_timer, name="stop_timer"),
]

