from django.urls import path
from . import views

urlpatterns = [
    path('chat/', views.chat, name='chatbot-chat'),
    path('gemini/status/', views.gemini_status, name='chatbot-gemini-status'),
    path('gemini/ping/', views.gemini_ping, name='chatbot-gemini-ping'),
    path('conversations/', views.conversations, name='chatbot-conversations'),
    path('conversations/<uuid:conversation_id>/', views.conversation_detail, name='chatbot-conversation-detail'),
    path('conversations/<uuid:conversation_id>/chat/', views.conversation_chat, name='chatbot-conversation-chat'),
    path(
        'conversations/<uuid:conversation_id>/messages/<int:message_id>/',
        views.conversation_message_detail,
        name='chatbot-conversation-message-detail',
    ),
]
