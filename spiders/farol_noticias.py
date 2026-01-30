import scrapy
from scrapy.crawler import CrawlerProcess
from datetime import datetime, timedelta
import re
import json

class FarolNoticiasSpider(scrapy.Spider):
    name = 'farol_noticias'
    
    custom_settings = {
        'USER_AGENT': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'FEED_FORMAT': 'json',
        'FEED_URI': 'farol_noticias.json',
        'FEED_EXPORT_ENCODING': 'utf-8',
        'CONCURRENT_REQUESTS': 1,
        'DOWNLOAD_DELAY': 2,
        'AUTOTHROTTLE_ENABLED': True,
        'ROBOTSTXT_OBEY': True,
        'LOG_LEVEL': 'INFO',
    }
    
    def __init__(self, *args, **kwargs):
        super(FarolNoticiasSpider, self).__init__(*args, **kwargs)
        # Data de referência: 30/01/2026 (ajuste conforme necessário)
        hoje = datetime(2026, 1, 30)
        self.data_limite = hoje - timedelta(days=4)
        self.logger.info(f"Filtrando notícias a partir de: {self.data_limite.strftime('%d/%m/%Y')}")
    
    def start_requests(self):
        """Inicia a coleta a partir da página principal"""
        yield scrapy.Request(
            url='https://faroldenoticias.com.br/',
            callback=self.parse_listagem
        )
    
    def parse_listagem(self, response):
        """Extrai links das notícias da página de listagem"""
        # Buscar links em diferentes possíveis locais
        links = response.css('a::attr(href)').getall()
        
        # Filtrar links que parecem ser de notícias
        padroes_noticias = [
            r'/noticia/',
            r'/\d{4}/\d{2}/',
            r'\.html$',
            r'\.php\?id=',
        ]
        
        links_filtrados = []
        for link in links:
            if link and link.startswith('/'):
                link = response.urljoin(link)
            
            if any(re.search(padrao, link) for padrao in padroes_noticias):
                if link not in links_filtrados:
                    links_filtrados.append(link)
        
        # Também buscar links em elementos específicos (baseado na imagem)
        seletores_diretos = [
            'h1 a::attr(href)',
            'h2 a::attr(href)',
            'article a::attr(href)',
            '.entry-title a::attr(href)',
            '.post-title a::attr(href)',
        ]
        
        for seletor in seletores_diretos:
            for link in response.css(seletor).getall():
                if link:
                    if link.startswith('/'):
                        link = response.urljoin(link)
                    if link not in links_filtrados:
                        links_filtrados.append(link)
        
        self.logger.info(f"Encontrados {len(links_filtrados)} links de notícias")
        
        # Processar cada link
        for link in links_filtrados[:50]:  # Limitar para teste
            yield scrapy.Request(
                url=link,
                callback=self.parse_noticia,
                errback=self.handle_error
            )
    
    def parse_noticia(self, response):
        """Extrai informações de uma página de notícia individual"""
        
        # 1. Extrair título
        titulo = None
        seletores_titulo = [
            'h1.entry-title::text',
            'h1.post-title::text',
            'h1::text',
            'header h1::text',
            '.post-header h1::text',
            'title::text',
        ]
        
        for seletor in seletores_titulo:
            titulo_temp = response.css(seletor).get()
            if titulo_temp and titulo_temp.strip():
                titulo = titulo_temp.strip()
                break
        
        if not titulo:
            titulo = "Título não encontrado"
        
        # 2. Extrair data de publicação (CRÍTICO)
        texto_pagina = response.text
        data_publicacao = None
        data_str = None
        
        # Buscar padrão "Publicado em DD/MM/AAAA HH:MM:SS"
        padrao = re.search(r'Publicado em (\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})', texto_pagina)
        
        if padrao:
            data_str = padrao.group(1)
        else:
            # Tentar outros formatos
            padroes_alternativos = [
                r'(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})',
                r'publicado.*?(\d{2}/\d{2}/\d{4})',
                r'Publicado.*?(\d{2}/\d{2}/\d{4})',
            ]
            
            for padrao_alt in padroes_alternativos:
                match = re.search(padrao_alt, texto_pagina, re.IGNORECASE)
                if match:
                    data_str = match.group(1)
                    break
        
        # Converter string para datetime
        if data_str:
            try:
                data_publicacao = datetime.strptime(data_str, '%d/%m/%Y %H:%M:%S')
            except ValueError:
                try:
                    # Tentar formato sem horas
                    data_publicacao = datetime.strptime(data_str, '%d/%m/%Y')
                except ValueError:
                    self.logger.warning(f"Formato de data inválido: {data_str}")
        
        # 3. Aplicar filtro de data (últimos 4 dias)
        if not data_publicacao:
            self.logger.warning(f"Data não encontrada para: {titulo[:50]}...")
            return
        
        if data_publicacao < self.data_limite:
            self.logger.info(f"Ignorando notícia antiga ({data_publicacao.strftime('%d/%m/%Y')}): {titulo[:50]}...")
            return
        
        # 4. Extrair conteúdo
        conteudo_completo = []
        
        # Priorizar seletores mais específicos
        seletores_conteudo = [
            '.entry-content p',
            '.post-content p',
            '.article-content p',
            '.content p',
            '.text p',
            'article p',
        ]
        
        conteudo_encontrado = False
        for seletor in seletores_conteudo:
            paragrafos = response.css(seletor)
            if len(paragrafos) >= 2:  # Pelo menos 2 parágrafos
                for p in paragrafos:
                    texto = p.xpath('string()').get()
                    if texto and texto.strip():
                        conteudo_completo.append(texto.strip())
                conteudo_encontrado = True
                break
        
        # Fallback: todos os parágrafos
        if not conteudo_encontrado:
            paragrafos = response.css('p')
            for p in paragrafos[:30]:  # Limitar para evitar conteúdo irrelevante
                texto = p.xpath('string()').get()
                if texto and len(texto.strip()) > 50:  # Filtrar textos muito curtos
                    conteudo_completo.append(texto.strip())
        
        conteudo_texto = ' '.join(conteudo_completo)
        
        # 5. Criar item final (SEM autor conforme solicitado)
        item = {
            'url': response.url,
            'titulo': titulo,
            'data': data_publicacao.strftime('%d/%m/%Y %H:%M:%S'),
            'conteudo': conteudo_texto,
            'data_coleta': datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
        }
        
        self.logger.info(f"Coletada: {titulo[:60]}... ({item['data']})")
        
        yield item
    
    def handle_error(self, failure):
        """Tratamento de erros nas requisições"""
        self.logger.error(f"Erro ao acessar URL: {failure.request.url}")