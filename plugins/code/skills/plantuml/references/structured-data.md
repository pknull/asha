# JSON and YAML

Use the directive that matches the input data. Minimize the example to the fields the reader needs. Quote JSON keys and strings. Preserve YAML indentation.

```plantuml
@startjson
{"parcel":{"id":42,"tags":["fragile","tracked"]}}
@endjson
```

```plantuml
@startyaml
parcel:
  id: 42
  tags:
    - fragile
    - tracked
@endyaml
```
