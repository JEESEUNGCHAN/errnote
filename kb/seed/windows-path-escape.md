---
env_tags: [windows, python]
---

## 에러

```
OSError: [Errno 22] Invalid argument: 'C:\\data\new.txt'

SyntaxError: (unicode error) 'unicodeescape' codec can't decode bytes in position 2-3: truncated \UXXXXXXXX escape
```

## 원인

Windows 경로의 역슬래시가 \n, \t, \U 같은 특수 문자로 읽힘

## 해결

경로 문자열 앞에 r을 붙이거나(r"C:\data\new.txt") 슬래시(/)나 pathlib을 쓴다
