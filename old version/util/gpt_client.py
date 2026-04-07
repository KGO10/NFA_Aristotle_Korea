from openai import AzureOpenAI
import time
import backoff
# from openai.error import RateLimitError
import openai


class GPTClient:
    def __init__(self, end_point, api_key, api_version, model):
        self.client = AzureOpenAI(
                        azure_endpoint=end_point,
                        api_key=api_key,
                        api_version=api_version
                    )
        self.model = model

    def _create_chat_completion(self, messages):
        return self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0,
            max_completion_tokens=3000,
            top_p=0.95,
            timeout=360,
            frequency_penalty=0,
            presence_penalty=0,
        )

    def get_gpt_output_with_retry(self, prompt):
        max_retry = 50
        retry = 0
        while True:
            try:
                message_text = [{"role":"user","content":prompt}]

                completion = self._create_chat_completion(message_text)
                res = completion.choices[0].message.content
        
                return res
            except Exception as e:
                time.sleep(15)
                retry += 1
                if retry >= max_retry:
                    return "Sorry, I am not able to understand your question. Please try again."
                else:
                    continue

    @backoff.on_exception(backoff.expo, openai.RateLimitError, max_time=300)

    def get_gpt_output(self, user_prompt, developer_prompt):
      
            
        message_text = [
            {"role": "system", "content": developer_prompt},  # Set system context
            {"role": "user", "content": user_prompt},
                    ]
        completion = self._create_chat_completion(message_text)
        res = completion.choices[0].message.content

        return res
    
    
    def get_gpt4v_output(self, prompt, img_str):
        message_text = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{img_str}"
                        }
                    },
                    {
                        "type": "text",
                        "text": prompt
                    }
                ]
            }
        ]
        
        completion = self._create_chat_completion(message_text)
        res = completion.choices[0].message.content
        
        return res