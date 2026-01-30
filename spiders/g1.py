import scrapy
from datetime import datetime, timedelta, timezone


class G1Spider(scrapy.Spider):
    name = "g1"
    allowed_domains = ["g1.globo.com"]

    start_urls = [
        "https://g1.globo.com",
        "https://g1.globo.com/politica/",
        "https://g1.globo.com/economia/",
        "https://g1.globo.com/mundo/",
    ]

    def parse(self, response):
        limite = datetime.now(timezone.utc) - timedelta(days=4)
        noticias_recentes = False

        for post in response.css("div.feed-post-body"):
            link = post.css("a.feed-post-link::attr(href)").get()
            data_str = post.css("span.feed-post-datetime::text").get()

            if not link or not data_str:
                continue

            # Caso "há X horas/minutos"
            if "há" in data_str.lower():
                noticias_recentes = True
                yield response.follow(link, self.parse_noticia)

            # Caso data absoluta
            else:
                try:
                    data = datetime.strptime(
                        data_str.strip(), "%d/%m/%Y"
                    ).replace(tzinfo=timezone.utc)

                    if data >= limite:
                        noticias_recentes = True
                        yield response.follow(link, self.parse_noticia)

                except ValueError:
                    pass

        # 🔴 CONTROLE DE PAGINAÇÃO (ESSENCIAL)
        if noticias_recentes:
            next_page = response.css("a.load-more::attr(href)").get()
            if next_page:
                yield response.follow(next_page, self.parse)

    def parse_noticia(self, response):
        titulo = response.css("h1::text").get()
        data_str = response.css("time::attr(datetime)").get()

        if not data_str:
            return

        data = datetime.fromisoformat(data_str)

        conteudo = " ".join(
            response.css("div.mc-article-body p::text").getall()
        )

        yield {
            "site": "G1",
            "titulo": titulo,
            "data": data.isoformat(),
            "conteudo": conteudo,
            "url": response.url,
        }
