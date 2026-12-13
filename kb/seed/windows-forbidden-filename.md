---
env_tags: [windows, python]
---

## 에러

```
OSError: [Errno 22] Invalid argument: 'out\\what is this?.txt'
```

## 원인

Windows 파일 이름에는 \ / : * ? " < > |를 쓸 수 없음

## 해결

파일 이름을 만들 때 금지 문자를 _로 바꾼다. 원래 제목은 파일 안이나 목록에 따로 남긴다
