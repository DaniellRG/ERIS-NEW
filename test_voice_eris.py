import torch
from transformers import VoiceboxForConditionalGeneration, AutoTokenizer

def synthesize_audio(text, model_name="facebook/voicebox-base"):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = VoiceboxForConditionalGeneration.from_pretrained(model_name).to(device)
    
    inputs = tokenizer(text, return_tensors="pt").to(device)
    
    with torch.no_grad():
        output = model.generate(**inputs, max_length=1024)
        
    return output

if __name__ == "__main__":
    test_text = "Hello, this is a test of the Voicebox synthesis model."
    try:
        audio_data = synthesize_audio(test_text)
        print(f"Synthesis successful. Output shape: {audio_data.shape}")
    except Exception as e:
        print(f"Synthesis failed: {e}")
