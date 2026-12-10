# Демо: дерево в сайдбаре

Изолированный макет меню. Не подключён к приложению, маршрутам и базе данных; данные статические.

## Сборка

Из корня репозитория:

```bash
NODE_PATH=app/frontend/node_modules app/frontend/node_modules/.bin/esbuild \
  development/demo/sidebar-tree/demo.jsx \
  --bundle --outfile=development/demo/sidebar-tree/demo.js \
  --format=iife --jsx=automatic --target=es2022 \
  --define:process.env.NODE_ENV='"production"' \
  --loader:.woff2=dataurl --loader:.woff=dataurl --loader:.ttf=dataurl --loader:.svg=text
```

CSS собирается рядом в `demo.css` из `styles.css` и стилей Astryx.

## Запуск

```bash
python3 -m http.server 4317 --bind 127.0.0.1 --directory development/demo/sidebar-tree
```

Открыть http://127.0.0.1:4317/ — доступны варианты «Сейчас» и «Группы»,
переключатель темы, свёртывание и изменение ширины рейла.
