---
env_tags: [windows, python]
---

## 에러

```
UnicodeDecodeError: 'cp949' codec can't decode byte 0xec in position 20: illegal multibyte sequence
```

## 원인

UTF-8로 저장된 파일을 열 때 encoding을 안 적어 Windows 기본값인 cp949로 읽음

## 해결

파일을 여는 곳에 encoding="utf-8"을 적는다 (open, read_text, subprocess의 text=True 모두)
