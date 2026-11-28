---
layout: default
title: 스마트팜 개발 노트
---

온실에 사람이 없을 때 어떤 일은 바로 처리하고, 어떤 일은 운영자에게 물어봐야 할까. 환기 팬과 관수 펌프에 서로 다른 기준을 두고, 센서값을 바꿔 가며 확인한 내용을 정리했다.

## 글 목록

{% for post in site.posts %}
- [{{ post.title }}]({{ post.url | relative_url }}) · {{ post.date | date: "%Y-%m-%d" }}
{% endfor %}

{% if site.github.repository_url %}
[코드와 데모 실행법]({{ site.github.repository_url }}#readme) · [센서와 텔레그램 연결법]({{ site.github.repository_url }}/blob/main/SMARTFARM.md)
{% endif %}
