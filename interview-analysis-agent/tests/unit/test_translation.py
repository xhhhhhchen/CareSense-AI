import os
from unittest.mock import MagicMock, patch
from app.tools import translate_dialect_text

def test_translate_dialect_text_mock_fallback():
    # Remove GOOGLE_API_KEY if present
    original_key = os.environ.get("GOOGLE_API_KEY")
    if "GOOGLE_API_KEY" in os.environ:
        del os.environ["GOOGLE_API_KEY"]
    
    try:
        res = translate_dialect_text("No lah, the system so laggy, cannot load search page one", "Singlish")
        assert res["status"] == "success"
        assert res["detected_dialect"] == "Singlish"
        assert "[Mock translation to English]" in res["translated_text"]
    finally:
        if original_key is not None:
            os.environ["GOOGLE_API_KEY"] = original_key

@patch("app.tools.genai.Client")
def test_translate_dialect_text_api_call(mock_client_class):
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    
    mock_response = MagicMock()
    mock_response.text = "No, the system is very laggy and it cannot load the search page."
    mock_client.models.generate_content.return_value = mock_response
    
    # Temporarily set GOOGLE_API_KEY to ensure API logic is called
    original_key = os.environ.get("GOOGLE_API_KEY")
    os.environ["GOOGLE_API_KEY"] = "fake-api-key"
    
    try:
        res = translate_dialect_text("No lah, the system so laggy, cannot load search page one", "Singlish")
        assert res["status"] == "success"
        assert res["detected_dialect"] == "Singlish"
        assert res["translated_text"] == "No, the system is very laggy and it cannot load the search page."
        
        # Verify that generate_content was called on mock client
        mock_client.models.generate_content.assert_called_once()
        args, kwargs = mock_client.models.generate_content.call_args
        # kwargs['contents'] is the prompt containing "Singlish"
        assert "Singlish" in kwargs["contents"]
    finally:
        if original_key is not None:
            os.environ["GOOGLE_API_KEY"] = original_key
        else:
            if "GOOGLE_API_KEY" in os.environ:
                del os.environ["GOOGLE_API_KEY"]

@patch("app.tools.genai.Client")
def test_translate_dialect_text_api_error(mock_client_class):
    # Test error handling when API call throws an exception
    mock_client = MagicMock()
    mock_client_class.return_value = mock_client
    mock_client.models.generate_content.side_effect = Exception("API error")
    
    original_key = os.environ.get("GOOGLE_API_KEY")
    os.environ["GOOGLE_API_KEY"] = "fake-api-key"
    
    try:
        res = translate_dialect_text("Some text", "Singlish")
        assert res["status"] == "error"
        assert "API error" in res["message"]
    finally:
        if original_key is not None:
            os.environ["GOOGLE_API_KEY"] = original_key
        else:
            if "GOOGLE_API_KEY" in os.environ:
                del os.environ["GOOGLE_API_KEY"]


@patch("openai.OpenAI")
def test_translate_dialect_text_openai_path(mock_openai_class):
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    
    mock_response = MagicMock()
    mock_choice = MagicMock()
    mock_message = MagicMock()
    mock_message.content = "No, the system is laggy."
    mock_choice.message = mock_message
    mock_response.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_response

    # Temporarily set MODEL_PROVIDER=openai
    orig_provider = os.environ.get("MODEL_PROVIDER")
    os.environ["MODEL_PROVIDER"] = "openai"
    
    try:
        res = translate_dialect_text("No lah, the system so laggy", "Singlish")
        assert res["status"] == "success"
        assert res["translated_text"] == "No, the system is laggy."
        mock_client.chat.completions.create.assert_called_once()
    finally:
        if orig_provider is not None:
            os.environ["MODEL_PROVIDER"] = orig_provider
        else:
            if "MODEL_PROVIDER" in os.environ:
                del os.environ["MODEL_PROVIDER"]
