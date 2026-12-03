# Frontend: nginx sirve los ficheros estaticos y hace de proxy de /api hacia FastAPI
FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
# Solo los ficheros publicos (nginx.conf y este Dockerfile no se sirven al navegador)
COPY index.html styles.css app.js /usr/share/nginx/html/
