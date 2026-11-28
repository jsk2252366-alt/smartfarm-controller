---
layout: default
title: 스마트팜 개발 노트
---

온실 센서와 장치를 연결하는 Python 제어기를 만들면서 내린 설계 결정과 테스트 결과를 기록합니다.

## 글 목록

{% for post in site.posts %}
- [{{ post.title }}]({{ post.url | relative_url }}) · {{ post.date | date: "%Y-%m-%d" }}
{% endfor %}

{% if site.github.repository_url %}
[GitHub에서 코드 보기]({{ site.github.repository_url }})
{% endif %}
