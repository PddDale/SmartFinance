import sqlite3
from datetime import datetime, date, timedelta
import calendar
import json
if __package__:
    from .database import CATEGORIAS_PADRAO, get_db_connection, calcular_fatura_e_vencimento, gerar_parcelas_compra, add_months
else:
    from database import CATEGORIAS_PADRAO, get_db_connection, calcular_fatura_e_vencimento, gerar_parcelas_compra, add_months

def formatar_moeda(valor):
    """Formata um float para padrão de moeda brasileira R$ 1.234,56."""
    if valor is None:
        valor = 0.0
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def get_configuracoes(ano=None, ano_mes=None):
    """Recupera preferências, saldos e renda mensal do ano selecionado."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM configuracoes WHERE id = 1;")
    row = cursor.fetchone()

    if not row:
        conn.close()
        return {
            "salario": 0.0,
            "outras_rendas": 0.0,
            "renda_total": 0.0,
            "renda_total_media": 0.0,
            "saldo_conta_corrente": 0.0,
            "valor_investido": 0.0,
            "patrimonio_total": 0.0,
            "data_atualizacao": "",
            "salario_anual": 0.0,
            "outras_rendas_anuais": 0.0,
            "ano_ativo": date.today().year,
            "formato_data": "dd/mm/aaaa",
            "renda_variavel_mensal": False,
            "rendas_mensais": []
        }

    ano_ativo = int(ano or row["ano_ativo"] or date.today().year)
    cursor.execute("SELECT salario_mensal, outras_rendas_mensais FROM rendas_anuais WHERE ano = ?;", (ano_ativo,))
    renda_ano = cursor.fetchone()
    salario = float((renda_ano["salario_mensal"] if renda_ano else row["salario"]) or 0.0)
    outras_rendas = float((renda_ano["outras_rendas_mensais"] if renda_ano else row["outras_rendas"]) or 0.0)
    renda_variavel_mensal = bool(row["renda_variavel_mensal"])
    cursor.execute(
        "SELECT ano_mes, salario, outras_rendas FROM rendas_mensais "
        "WHERE ano_mes BETWEEN ? AND ? ORDER BY ano_mes;",
        (f"{ano_ativo:04d}-01", f"{ano_ativo:04d}-12"),
    )
    rendas_salvas = {
        r["ano_mes"]: {
            "salario": float(r["salario"]),
            "outras_rendas": float(r["outras_rendas"]),
        }
        for r in cursor.fetchall()
    }
    rendas_mensais = [
        {
            "ano_mes": f"{ano_ativo:04d}-{mes:02d}",
            "salario": rendas_salvas.get(
                f"{ano_ativo:04d}-{mes:02d}", {}
            ).get("salario", salario),
            "outras_rendas": rendas_salvas.get(
                f"{ano_ativo:04d}-{mes:02d}", {}
            ).get("outras_rendas", outras_rendas),
        }
        for mes in range(1, 13)
    ]
    if renda_variavel_mensal and ano_mes:
        renda_do_mes = rendas_salvas.get(ano_mes, {
            "salario": salario,
            "outras_rendas": outras_rendas,
        })
        salario = renda_do_mes["salario"]
        outras_rendas = renda_do_mes["outras_rendas"]
    saldo_cc = float(row["saldo_conta_corrente"] or 0.0)
    invest = float(row["valor_investido"] or 0.0)
    conn.close()

    return {
        "salario": salario,
        "salario_anual": sum(r["salario"] for r in rendas_mensais)
            if renda_variavel_mensal else salario * 12,
        "outras_rendas": outras_rendas,
        "outras_rendas_anuais": sum(r["outras_rendas"] for r in rendas_mensais)
            if renda_variavel_mensal else outras_rendas * 12,
        "renda_total": salario + outras_rendas,
        "renda_total_media": (
            sum(r["salario"] + r["outras_rendas"] for r in rendas_mensais) / 12
            if renda_variavel_mensal else salario + outras_rendas
        ),
        "saldo_conta_corrente": saldo_cc,
        "valor_investido": invest,
        "patrimonio_total": saldo_cc + invest,
        "data_atualizacao": row["data_atualizacao"] or "",
        "ano_ativo": ano_ativo,
        "formato_data": row["formato_data"] or "dd/mm/aaaa",
        "renda_variavel_mensal": renda_variavel_mensal,
        "rendas_mensais": rendas_mensais,
    }

def update_configuracoes(
    salario, outras_rendas, saldo_conta_corrente, valor_investido,
    ano=None, formato_data=None, renda_variavel_mensal=False,
    rendas_mensais=None,
):
    """Atualiza rendas do ano, saldos e preferências gerais."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT ano_ativo FROM configuracoes WHERE id = 1;")
    config = cursor.fetchone()
    ano = int(ano or (config["ano_ativo"] if config else date.today().year))
    cursor.execute("""
        INSERT INTO rendas_anuais (ano, salario_mensal, outras_rendas_mensais, data_atualizacao)
        VALUES (?, ?, ?, datetime('now', 'localtime'))
        ON CONFLICT(ano) DO UPDATE SET
            salario_mensal = excluded.salario_mensal,
            outras_rendas_mensais = excluded.outras_rendas_mensais,
            data_atualizacao = excluded.data_atualizacao;
    """, (ano, salario, outras_rendas))
    cursor.execute("""
        UPDATE configuracoes
        SET salario = ?, outras_rendas = ?, saldo_conta_corrente = ?, valor_investido = ?,
            ano_ativo = ?, formato_data = COALESCE(?, formato_data),
            renda_variavel_mensal = ?,
            data_atualizacao = datetime('now', 'localtime')
        WHERE id = 1;
    """, (
        salario, outras_rendas, saldo_conta_corrente, valor_investido, ano,
        formato_data, 1 if renda_variavel_mensal else 0,
    ))
    if renda_variavel_mensal and rendas_mensais:
        cursor.executemany("""
            INSERT INTO rendas_mensais
                (ano_mes, salario, outras_rendas, data_atualizacao)
            VALUES (?, ?, ?, datetime('now', 'localtime'))
            ON CONFLICT(ano_mes) DO UPDATE SET
                salario = excluded.salario,
                outras_rendas = excluded.outras_rendas,
                data_atualizacao = excluded.data_atualizacao;
        """, [
            (f"{ano:04d}-{mes:02d}", valores["salario"], valores["outras_rendas"])
            for mes, valores in enumerate(rendas_mensais, start=1)
        ])
    conn.commit()
    conn.close()

def update_ano_ativo(ano):
    """Persiste o ano selecionado e inicializa a renda deste ano, se necessário."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT salario, outras_rendas FROM configuracoes WHERE id = 1;")
    config = cursor.fetchone()
    if config is None:
        conn.close()
        raise ValueError("As configurações financeiras não foram inicializadas.")
    cursor.execute("""
        INSERT OR IGNORE INTO rendas_anuais (ano, salario_mensal, outras_rendas_mensais, data_atualizacao)
        VALUES (?, ?, ?, datetime('now', 'localtime'));
    """, (ano, config["salario"], config["outras_rendas"]))
    cursor.execute("UPDATE configuracoes SET ano_ativo = ? WHERE id = 1;", (ano,))
    conn.commit()
    conn.close()

def update_saldos(saldo_conta_corrente, valor_investido):
    """Atualização rápida do saldo da conta corrente e investimentos."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE configuracoes
        SET saldo_conta_corrente = ?, valor_investido = ?,
            data_atualizacao = datetime('now', 'localtime')
        WHERE id = 1;
    """, (saldo_conta_corrente, valor_investido))
    conn.commit()
    conn.close()

def get_limites_categoria():
    """Recupera a lista de categorias com seus respectivos limites mensais."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM limites_categoria ORDER BY categoria ASC;")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_limite_categoria(categoria, limite_mensal):
    """Atualiza o limite mensal de uma categoria."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE limites_categoria
        SET limite_mensal = ?
        WHERE categoria = ?;
    """, (limite_mensal, categoria))
    conn.commit()
    conn.close()

def get_cartoes():
    """Recupera todos os cartões cadastrados e calcula seus limites comprometidos."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM cartoes WHERE ativo = 1 ORDER BY nome ASC;")
    cartoes_rows = cursor.fetchall()

    hoje = date.today()
    dia_hoje = hoje.day
    cartoes = []
    for crow in cartoes_rows:
        cid = crow["id"]
        limite_total = float(crow["limite_total"])
        limite_ilimitado = bool(crow["limite_ilimitado"])
        fechamento_dia = crow["fechamento_dia"]
        vencimento_dia = crow["vencimento_dia"]
        inicio_fatura = hoje
        if hoje.day >= fechamento_dia:
            inicio_fatura = add_months(hoje, 1)
        mes_atual_str = inicio_fatura.strftime("%Y-%m")

        # Pagamentos parciais reduzem o comprometimento sem marcar a fatura
        # como quitada; a quitação integral também atualiza os itens da fatura.
        fatura_corrente_str = mes_atual_str
        cursor.execute("""
            SELECT COALESCE(pago, 0) AS pago, COALESCE(valor_pago, 0) AS valor_pago
            FROM faturas_pagamento
            WHERE cartao_id = ? AND ano_mes = ?;
        """, (cid, fatura_corrente_str))
        fatura_status = cursor.fetchone()
        fatura_corrente_paga = bool(fatura_status and fatura_status["pago"])
        cursor.execute("""
            SELECT COALESCE(SUM(valor_pago), 0.0)
            FROM faturas_pagamento
            WHERE cartao_id = ? AND pago = 0;
        """, (cid,))
        pagamentos_faturas_parciais = float(cursor.fetchone()[0])

        cursor.execute("""
            SELECT COALESCE(SUM(CASE WHEN tipo IN ('Estorno', 'Pagamento avulso')
                THEN -valor ELSE valor END), 0.0) FROM lancamentos
            WHERE cartao_id = ? AND mes_vencimento = ?;
        """, (cid, fatura_corrente_str))
        gasto_avulso_aberto = 0.0 if fatura_corrente_paga else float(cursor.fetchone()[0])

        # Faturas que vencem neste mês ou depois ainda comprometem o limite.
        cursor.execute("""
            SELECT COALESCE(SUM(CASE WHEN tipo IN ('Estorno', 'Pagamento avulso')
                THEN -valor ELSE valor END), 0.0) FROM lancamentos
            WHERE cartao_id = ?
                AND COALESCE(mes_vencimento, fatura_mes) >= ?
                AND NOT EXISTS (
                    SELECT 1 FROM faturas_pagamento fp
                    WHERE fp.cartao_id = lancamentos.cartao_id
                      AND fp.ano_mes = COALESCE(lancamentos.mes_vencimento, lancamentos.fatura_mes)
                      AND fp.pago = 1
                );
        """, (cid, mes_atual_str))
        gasto_avulso_pendente = float(cursor.fetchone()[0])

        cursor.execute("""
            SELECT COALESCE(SUM(p.valor), 0.0)
            FROM parcelas_detalhe p
            JOIN compras_parceladas c ON p.compra_id = c.id
            WHERE c.cartao_id = ? AND p.ano_mes = ? AND p.status = 'Pendente'
              AND p.numero_parcela > 0;
        """, (cid, fatura_corrente_str))
        gasto_parcelas_aberto = 0.0 if fatura_corrente_paga else float(cursor.fetchone()[0])

        # Recorrentes ativos alocados neste cartão
        cursor.execute("""
            SELECT COALESCE(SUM(r.valor_mensal), 0.0)
            FROM gastos_recorrentes r
            LEFT JOIN recorrentes_status_mes s
                ON s.recorrente_id = r.id AND s.ano_mes = ?
            WHERE r.cartao_id = ?
                AND COALESCE(s.ativo, r.ativo_padrao) = 1
                AND COALESCE(s.pago, 0) = 0
                AND s.lancamento_id IS NULL;
        """, (fatura_corrente_str, cid))
        gasto_recorrente_mes = 0.0 if fatura_corrente_paga else float(cursor.fetchone()[0])

        fatura_aberta_total = gasto_avulso_aberto + gasto_parcelas_aberto + gasto_recorrente_mes

        # Uma recorrência ativa compromete uma cobrança futura mesmo quando a
        # cobrança do mês corrente já foi lançada e paga. Como a recorrência é
        # mensal e não tem data final, uma única cobrança futura é a projeção
        # finita que deve ser reservada no limite.
        cursor.execute("""
            SELECT COALESCE(SUM(r.valor_mensal), 0.0)
            FROM gastos_recorrentes r
            LEFT JOIN recorrentes_status_mes s
                ON s.recorrente_id = r.id AND s.ano_mes = ?
            WHERE r.cartao_id = ?
              AND COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) <= ?
              AND COALESCE(s.ativo, r.ativo_padrao) = 1;
        """, (fatura_corrente_str, cid, fatura_corrente_str))
        recorrencias_comprometidas = float(cursor.fetchone()[0])

        # Todo saldo de parcelas ainda pendente compromete o limite, não apenas
        # a parcela do mês corrente.
        cursor.execute("""
            SELECT COALESCE(SUM(p.valor), 0.0)
            FROM parcelas_detalhe p
            JOIN compras_parceladas c ON p.compra_id = c.id
            WHERE c.cartao_id = ? AND p.status = 'Pendente'
              AND p.numero_parcela > 0;
        """, (cid,))
        total_parcelas_futuras = float(cursor.fetchone()[0])

        cursor.execute("""
            SELECT COALESCE(SUM(c.entrada), 0.0)
            FROM compras_parceladas c
            WHERE c.cartao_id = ? AND c.entrada_paga = 0;
        """, (cid,))
        entradas_pendentes = float(cursor.fetchone()[0])

        limite_comprometido = (
            gasto_avulso_pendente + total_parcelas_futuras
            + recorrencias_comprometidas
            + entradas_pendentes - pagamentos_faturas_parciais
        )
        limite_disponivel = None if limite_ilimitado else max(0.0, limite_total - limite_comprometido)
        pct_uso = (limite_comprometido / limite_total * 100) if limite_total > 0 and not limite_ilimitado else 0.0

        # Datas do próximo fechamento e próximo vencimento
        # Próximo fechamento:
        if dia_hoje < fechamento_dia:
            prox_fech_date = date(hoje.year, hoje.month, min(fechamento_dia, calendar.monthrange(hoje.year, hoje.month)[1]))
        else:
            prox_mes = add_months(hoje, 1)
            prox_fech_date = date(prox_mes.year, prox_mes.month, min(fechamento_dia, calendar.monthrange(prox_mes.year, prox_mes.month)[1]))

        # Próximo vencimento:
        if vencimento_dia > fechamento_dia:
            prox_venc_date = date(prox_fech_date.year, prox_fech_date.month, min(vencimento_dia, calendar.monthrange(prox_fech_date.year, prox_fech_date.month)[1]))
        else:
            vm = add_months(prox_fech_date, 1)
            prox_venc_date = date(vm.year, vm.month, min(vencimento_dia, calendar.monthrange(vm.year, vm.month)[1]))

        cartoes.append({
            "id": cid,
            "nome": crow["nome"],
            "limite_total": limite_total,
            "limite_ilimitado": limite_ilimitado,
            "fechamento_dia": fechamento_dia,
            "vencimento_dia": vencimento_dia,
            "cor": crow["cor"] or "#3b82f6",
            "bandeira": crow["bandeira"] or "Mastercard",
            "validade": crow["validade"],
            "fatura_aberta": fatura_aberta_total,
            "limite_comprometido": limite_comprometido,
            "limite_disponivel": limite_disponivel,
            "percentual_uso": round(pct_uso, 1),
            "proximo_fechamento": prox_fech_date.isoformat(),
            "proximo_vencimento": prox_venc_date.isoformat()
        })

    conn.close()
    return cartoes


def _total_fatura_pendente(cursor, cartao_id, ano_mes):
    cursor.execute("""
        SELECT COALESCE(SUM(CASE WHEN tipo IN ('Estorno', 'Pagamento avulso')
            THEN -valor ELSE valor END), 0.0)
        FROM lancamentos
        WHERE cartao_id = ? AND mes_vencimento = ?;
    """, (cartao_id, ano_mes))
    total = float(cursor.fetchone()[0])
    cursor.execute("""
        SELECT COALESCE(SUM(p.valor), 0.0)
        FROM parcelas_detalhe p
        JOIN compras_parceladas c ON p.compra_id = c.id
        WHERE c.cartao_id = ? AND p.ano_mes = ? AND p.status != 'Pago'
          AND p.numero_parcela > 0;
    """, (cartao_id, ano_mes))
    total += float(cursor.fetchone()[0])
    cursor.execute("""
        SELECT COALESCE(SUM(r.valor_mensal), 0.0)
        FROM gastos_recorrentes r
        LEFT JOIN recorrentes_status_mes s
            ON s.recorrente_id = r.id AND s.ano_mes = ?
        WHERE r.cartao_id = ?
          AND COALESCE(s.ativo, r.ativo_padrao) = 1
          AND COALESCE(s.pago, 0) = 0
          AND s.lancamento_id IS NULL;
    """, (ano_mes, cartao_id))
    total += float(cursor.fetchone()[0])
    cursor.execute("""
        SELECT COALESCE(SUM(c.entrada), 0.0)
        FROM compras_parceladas c
        WHERE c.cartao_id = ? AND c.mes_inicio = ? AND c.entrada_paga = 0;
    """, (cartao_id, ano_mes))
    return round(total + float(cursor.fetchone()[0]), 2)


def marcar_fatura_paga(cartao_id, ano_mes, valor_pago=None):
    """Registra pagamento integral ou parcial e libera somente o valor pago."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute(
            "SELECT id FROM cartoes WHERE id = ? AND ativo = 1;",
            (cartao_id,),
        )
        if not cursor.fetchone():
            raise ValueError("O cartão selecionado não existe.")
        total_fatura = _total_fatura_pendente(cursor, cartao_id, ano_mes)
        cursor.execute("""
            SELECT COALESCE(valor_pago, 0) AS valor_pago
            FROM faturas_pagamento WHERE cartao_id = ? AND ano_mes = ?;
        """, (cartao_id, ano_mes))
        registro = cursor.fetchone()
        acumulado = float(registro["valor_pago"]) if registro else 0.0
        valor = total_fatura if valor_pago is None else float(valor_pago)
        if total_fatura > 0 and valor <= 0:
            raise ValueError("Informe um pagamento entre zero e o saldo da fatura.")
        novo_total_pago = min(total_fatura, acumulado + valor)
        quitada = novo_total_pago >= total_fatura - 0.005
        cursor.execute("""
            INSERT INTO faturas_pagamento
                (cartao_id, ano_mes, pago, valor_pago, data_pagamento)
            VALUES (?, ?, ?, ?, date('now', 'localtime'))
            ON CONFLICT(cartao_id, ano_mes) DO UPDATE SET
                pago = excluded.pago, valor_pago = excluded.valor_pago,
                data_pagamento = excluded.data_pagamento;
        """, (cartao_id, ano_mes, 1 if quitada else 0, novo_total_pago))
        if not quitada:
            conn.commit()
            return
        cursor.execute("""
            UPDATE parcelas_detalhe
            SET status = 'Pago', metodo_pagamento_pago = 'Pagamento da fatura'
            WHERE ano_mes = ?
              AND compra_id IN (
                  SELECT id FROM compras_parceladas
                  WHERE cartao_id = ?
              )
              AND status != 'Pago';
        """, (ano_mes, cartao_id))
        cursor.execute("""
            UPDATE compras_parceladas
            SET entrada_paga = 1
            WHERE cartao_id = ? AND mes_inicio = ? AND entrada_paga = 0;
        """, (cartao_id, ano_mes))
        cursor.execute("""
            SELECT r.id, r.descricao, r.valor_mensal, r.categoria, r.dia_cobranca,
                   s.lancamento_id, s.cartao_id_pago
            FROM gastos_recorrentes r
            LEFT JOIN recorrentes_status_mes s
                ON s.recorrente_id = r.id AND s.ano_mes = ?
            WHERE r.cartao_id = ?
              AND COALESCE(s.ativo, r.ativo_padrao) = 1
              AND COALESCE(s.pago, 0) = 0;
        """, (ano_mes, cartao_id))
        recorrentes_pendentes = cursor.fetchall()
        ano, mes = (int(parte) for parte in ano_mes.split("-"))
        for recorrente in recorrentes_pendentes:
            lancamento_id = recorrente["lancamento_id"]
            cartao_usado = recorrente["cartao_id_pago"] or cartao_id
            if not lancamento_id:
                dia = min(
                    int(recorrente["dia_cobranca"] or 1),
                    calendar.monthrange(ano, mes)[1],
                )
                data_cobranca = date(ano, mes, dia).isoformat()
                lancamento_id, cartao_usado = _inserir_lancamento(
                    cursor,
                    data_cobranca,
                    recorrente["descricao"],
                    recorrente["categoria"],
                    float(recorrente["valor_mensal"]),
                    f"Pagamento recorrente de {ano_mes} (cadastro #{recorrente['id']}).",
                    "Cartão de Crédito",
                    cartao_id,
                )
            cursor.execute("""
                INSERT INTO recorrentes_status_mes (
                    recorrente_id, ano_mes, ativo, pago, metodo_pagamento_pago,
                    cartao_id_pago, lancamento_id
                ) VALUES (?, ?, 1, 1, 'Pagamento da fatura', ?, ?)
                ON CONFLICT(recorrente_id, ano_mes) DO UPDATE SET
                    pago = 1, metodo_pagamento_pago = excluded.metodo_pagamento_pago,
                    cartao_id_pago = excluded.cartao_id_pago,
                    lancamento_id = excluded.lancamento_id;
            """, (recorrente["id"], ano_mes, cartao_usado, lancamento_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_notificacoes_cartoes():
    """Retorna cartões que vencem em até cinco dias e ainda não foram confirmados."""
    hoje = date.today()
    limite = hoje + timedelta(days=5)
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT c.id, c.nome, c.validade, COALESCE(n.pago, 0) AS pago
        FROM cartoes c
        LEFT JOIN notificacoes_pagamento n
          ON n.tipo = 'cartao_validade' AND n.referencia = CAST(c.id AS TEXT)
        WHERE c.ativo = 1 AND c.validade IS NOT NULL AND c.validade != ''
    """).fetchall()
    conn.close()
    notificacoes = []
    for row in rows:
        try:
            validade = date.fromisoformat(row["validade"])
        except (TypeError, ValueError):
            continue
        if hoje <= validade <= limite and not row["pago"]:
            notificacoes.append(dict(row))
    return notificacoes


def marcar_notificacao_paga(tipo, referencia):
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO notificacoes_pagamento (tipo, referencia, pago)
        VALUES (?, ?, 1)
        ON CONFLICT(tipo, referencia) DO UPDATE SET pago = 1;
    """, (tipo, str(referencia)))
    conn.commit()
    conn.close()

def get_notificacoes_financeiras(data_referencia=None):
    """Retorna parcelas, recorrências e eventos de cartão relevantes para o mês."""
    hoje = data_referencia or date.today()
    ano_mes = hoje.strftime("%Y-%m")
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT p.id, p.numero_parcela, p.total_parcelas, p.ano_mes,
               p.valor, p.data_vencimento, p.status,
               p.metodo_pagamento_pago, cp.descricao, cp.cartao_id,
               ct.nome AS cartao_nome
        FROM parcelas_detalhe p
        JOIN compras_parceladas cp ON cp.id = p.compra_id
        LEFT JOIN cartoes ct ON ct.id = cp.cartao_id
        WHERE p.ano_mes = ? AND p.status != 'Pago'
        ORDER BY date(p.data_vencimento), cp.descricao COLLATE NOCASE;
    """, (ano_mes,))
    parcelas = [dict(row) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT r.id, r.descricao, r.valor_mensal, r.dia_cobranca,
               r.metodo_pagamento, r.cartao_id, ct.nome AS cartao_nome,
               COALESCE(s.ativo, r.ativo_padrao) AS ativo,
               COALESCE(s.pago, 0) AS pago,
               s.metodo_pagamento_pago,
               CASE WHEN s.lancamento_id IS NOT NULL THEN 1 ELSE 0 END
                   AS possui_lancamento
        FROM gastos_recorrentes r
        LEFT JOIN cartoes ct ON ct.id = r.cartao_id
        LEFT JOIN recorrentes_status_mes s
            ON s.recorrente_id = r.id AND s.ano_mes = ?
        WHERE COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) <= ?
        ORDER BY r.dia_cobranca, r.descricao COLLATE NOCASE;
    """, (ano_mes, ano_mes))
    recorrentes = [
        dict(row) for row in cursor.fetchall()
        if row["ativo"] and not row["pago"]
    ]

    cursor.execute("""
        SELECT c.id, c.nome, c.fechamento_dia, c.vencimento_dia,
               COALESCE(fp.pago, 0) AS fatura_paga,
               COALESCE(fp.valor_pago, 0) AS valor_fatura_pago,
               COALESCE((
                   SELECT SUM(CASE WHEN l.tipo IN ('Estorno', 'Pagamento avulso')
                       THEN -l.valor ELSE l.valor END)
                   FROM lancamentos l
                   WHERE l.cartao_id = c.id AND l.mes_vencimento = ?
               ), 0) AS gastos_avulsos,
               COALESCE((
                   SELECT SUM(p.valor)
                   FROM parcelas_detalhe p
                   JOIN compras_parceladas cp ON cp.id = p.compra_id
                   WHERE cp.cartao_id = c.id AND p.ano_mes = ?
                     AND p.status != 'Pago'
               ), 0) AS gastos_parcelas,
               COALESCE((
                   SELECT SUM(r.valor_mensal)
                   FROM gastos_recorrentes r
                   LEFT JOIN recorrentes_status_mes rs
                       ON rs.recorrente_id = r.id AND rs.ano_mes = ?
                   WHERE r.cartao_id = c.id
                     AND COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) <= ?
                     AND COALESCE(rs.ativo, r.ativo_padrao) = 1
                     AND COALESCE(rs.pago, 0) = 0
                     AND rs.lancamento_id IS NULL
               ), 0) AS gastos_recorrentes
        FROM cartoes c
        LEFT JOIN faturas_pagamento fp
            ON fp.cartao_id = c.id AND fp.ano_mes = ?
        WHERE c.ativo = 1
        ORDER BY c.nome COLLATE NOCASE;
    """, (ano_mes, ano_mes, ano_mes, ano_mes, ano_mes))
    cartoes = [dict(row) for row in cursor.fetchall()]
    conn.close()

    validade_notificacoes = [
        {
            **item,
            "tipo": "validade_cartao",
            "data": item["validade"],
        }
        for item in get_notificacoes_cartoes()
    ]
    fechamento_notificacoes = []
    pagamento_notificacoes = []
    for cartao in cartoes:
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        data_fechamento = date(
            hoje.year, hoje.month,
            min(int(cartao["fechamento_dia"]), ultimo_dia),
        )
        data_pagamento = date(
            hoje.year, hoje.month,
            min(int(cartao["vencimento_dia"]), ultimo_dia),
        )
        if hoje <= data_fechamento:
            fechamento_notificacoes.append({
                "tipo": "fechamento_cartao",
                "cartao_id": cartao["id"],
                "cartao_nome": cartao["nome"],
                "data": data_fechamento.isoformat(),
                "texto": (
                    f"O cartão {cartao['nome']} fecha a fatura em "
                    f"{data_fechamento.isoformat()}."
                ),
            })
        total_fatura = (
            float(cartao["gastos_avulsos"] or 0)
            + float(cartao["gastos_parcelas"] or 0)
            + float(cartao["gastos_recorrentes"] or 0)
        )
        total_fatura = max(
            0.0, round(total_fatura - float(cartao["valor_fatura_pago"] or 0), 2)
        )
        if hoje > data_fechamento and total_fatura == 0 and not cartao["fatura_paga"]:
            marcar_fatura_paga(cartao["id"], ano_mes)
            cartao["fatura_paga"] = 1

        if not cartao["fatura_paga"]:
            pagamento_notificacoes.append({
                "tipo": "pagamento_cartao",
                "cartao_id": cartao["id"],
                "cartao_nome": cartao["nome"],
                "ano_mes": ano_mes,
                "data": data_pagamento.isoformat(),
                "valor": round(total_fatura, 2),
                "passou_data": hoje > data_pagamento,
            })

    def mensagem_pagamento(item, cartao_id=None, cartao_nome=None):
        pago = item.get("status") == "Pago" or item.get("pago")
        if not pago:
            return "Pagamento pendente"
        metodo = item.get("metodo_pagamento_pago") or item.get("metodo_pagamento")
        nome = cartao_nome or item.get("cartao_nome")
        if nome and metodo in {"Cartão de Crédito", "Pagamento da fatura"}:
            return f"Pago com Cartão de Crédito {nome}"
        return f"Pago com {metodo or 'método informado'}"

    return {
        "parcelas": [
            {
                **item,
                "mensagem_pagamento": mensagem_pagamento(item),
                "passou_data": item["data_vencimento"] < hoje.isoformat(),
            }
            for item in parcelas
        ],
        "recorrentes": [
            {
                **item,
                "data_vencimento": date(
                    hoje.year,
                    hoje.month,
                    min(
                        int(item["dia_cobranca"] or 1),
                        calendar.monthrange(hoje.year, hoje.month)[1],
                    ),
                ).isoformat(),
                "mensagem_pagamento": mensagem_pagamento(
                    item,
                    item["cartao_id"],
                    item["cartao_nome"],
                ),
                "passou_data": date(
                    hoje.year,
                    hoje.month,
                    min(
                        int(item["dia_cobranca"] or 1),
                        calendar.monthrange(hoje.year, hoje.month)[1],
                    ),
                ) < hoje,
            }
            for item in recorrentes
        ],
        "cartoes_fechamento": fechamento_notificacoes,
        "cartoes_pagamento": pagamento_notificacoes,
        "cartoes_validade": validade_notificacoes,
        "total": (
            len(parcelas) + len(recorrentes)
            + len(fechamento_notificacoes) + len(pagamento_notificacoes)
            + len(validade_notificacoes)
        ),
        "ano_mes": ano_mes,
    }

def get_resumo_mensal(ano_mes):
    """
    Calcula todos os indicadores do mês selecionado:
    - Renda Total (Salário + Outras Rendas)
    - Total de Gastos (Avulsos com vencimento no mês + Parcelas no mês + Recorrentes ativos)
    - Saldo Líquido
    - % do Limite Utilizado
    - Progresso por Categoria
    - Faturas de Cartão no Mês
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    config = get_configuracoes(int(ano_mes[:4]), ano_mes)
    renda_total = config["renda_total"]

    # 1. Limites por categoria
    cursor.execute("SELECT categoria, limite_mensal, icone, cor FROM limites_categoria;")
    cat_rows = cursor.fetchall()
    categorias_map = {}
    limite_total_estipulado = 0.0
    for r in cat_rows:
        categorias_map[r["categoria"]] = {
            "categoria": r["categoria"],
            "limite": float(r["limite_mensal"]),
            "icone": r["icone"],
            "cor": r["cor"],
            "gasto_avulso": 0.0,
            "gasto_parcelas": 0.0,
            "gasto_recorrente": 0.0,
            "gasto_total": 0.0
        }
        limite_total_estipulado += float(r["limite_mensal"])

    # 2. Lançamentos avulsos
    # Lançamentos no cartão são alocados no mes_vencimento (ou fatura); lançamentos de outros métodos no ano_mes
    cursor.execute("""
        SELECT l.*, c.nome as cartao_nome, c.cor as cartao_cor,
               lim.cor as categoria_cor, lim.icone as categoria_icone
        FROM lancamentos l
        LEFT JOIN cartoes c ON l.cartao_id = c.id
        LEFT JOIN limites_categoria lim ON l.categoria = lim.categoria
        WHERE (l.cartao_id IS NOT NULL AND l.mes_vencimento = ?)
           OR (l.cartao_id IS NULL AND l.ano_mes = ?)
        ORDER BY l.data DESC;
    """, (ano_mes, ano_mes))
    lancamentos_mes = [dict(r) for r in cursor.fetchall()]

    total_avulsos = 0.0
    for l in lancamentos_mes:
        cat = l["categoria"]
        val = float(l["valor"])
        if l["tipo"] in {"Estorno", "Pagamento avulso"}:
            val = -val
        total_avulsos += val
        if cat in categorias_map:
            categorias_map[cat]["gasto_avulso"] += val
        else:
            if "Outros" in categorias_map:
                categorias_map["Outros"]["gasto_avulso"] += val

    # 3. Compras Parceladas (Parcelas do mês)
    cursor.execute("""
        SELECT p.*, c.descricao as compra_descricao, c.categoria, c.metodo_pagamento,
               ct.nome as cartao_nome, ct.cor as cartao_cor
        FROM parcelas_detalhe p
        JOIN compras_parceladas c ON p.compra_id = c.id
        LEFT JOIN cartoes ct ON c.cartao_id = ct.id
        WHERE p.ano_mes = ?
        ORDER BY p.data_vencimento ASC;
    """, (ano_mes,))
    parcelas_mes = [dict(r) for r in cursor.fetchall()]

    total_parcelas = 0.0
    for p in parcelas_mes:
        cat = p["categoria"]
        val = float(p["valor"])
        if p["status"] != "Pago" and not p["lancamento_id"]:
            total_parcelas += val
        if cat in categorias_map:
            if p["status"] != "Pago" and not p["lancamento_id"]:
                categorias_map[cat]["gasto_parcelas"] += val
        else:
            if "Outros" in categorias_map and p["status"] != "Pago" and not p["lancamento_id"]:
                categorias_map["Outros"]["gasto_parcelas"] += val

    # 4. Gastos Recorrentes do Mês
    cursor.execute("""
        SELECT r.*, ct.nome as cartao_nome, ct.cor as cartao_cor,
               COALESCE(s.ativo, r.ativo_padrao) as status_mes,
               COALESCE(s.pago, 0) as pago, s.lancamento_id
        FROM gastos_recorrentes r
        LEFT JOIN recorrentes_status_mes s ON r.id = s.recorrente_id AND s.ano_mes = ?
        LEFT JOIN cartoes ct ON r.cartao_id = ct.id;
    """, (ano_mes,))
    recorrentes_todos = [dict(r) for r in cursor.fetchall()]

    recorrentes_ativos_mes = []
    total_recorrentes = 0.0
    for r in recorrentes_todos:
        if r["status_mes"] == 1:
            val = float(r["valor_mensal"])
            if not r["lancamento_id"] and not r["pago"]:
                total_recorrentes += val
            cat = r["categoria"]
            if not r["lancamento_id"] and not r["pago"]:
                if cat in categorias_map:
                    categorias_map[cat]["gasto_recorrente"] += val
                elif "Outros" in categorias_map:
                    categorias_map["Outros"]["gasto_recorrente"] += val
            recorrentes_ativos_mes.append(r)

    # 5. Consolidação de Gastos por Categoria
    categorias_lista = []
    for cat, dados in categorias_map.items():
        g_total = round(dados["gasto_avulso"] + dados["gasto_parcelas"] + dados["gasto_recorrente"], 2)
        dados["gasto_total"] = g_total
        lim = dados["limite"]
        dados["restante"] = round(lim - g_total, 2)
        pct = (g_total / lim * 100) if lim > 0 else (100.0 if g_total > 0 else 0.0)
        dados["percentual"] = round(pct, 1)

        if pct > 100:
            dados["status"] = "estourado"
            dados["badge_class"] = "bg-danger"
        elif pct >= 80:
            dados["status"] = "alerta"
            dados["badge_class"] = "bg-warning text-dark"
        else:
            dados["status"] = "normal"
            dados["badge_class"] = "bg-success"

        categorias_lista.append(dados)

    # Ordenar por maior gasto
    categorias_lista.sort(key=lambda x: x["gasto_total"], reverse=True)
    categorias_dashboard = [
        categoria for categoria in categorias_lista if categoria["limite"] > 0
    ]

    total_gastos = round(total_avulsos + total_parcelas + total_recorrentes, 2)
    saldo_liquido = round(renda_total - total_gastos, 2)
    pct_limite_global = round((total_gastos / limite_total_estipulado * 100), 1) if limite_total_estipulado > 0 else 0.0

    # 6. Faturas dos Cartões no mês selecionado
    cursor.execute("SELECT id, nome, cor FROM cartoes WHERE ativo = 1;")
    cartoes_db = cursor.fetchall()
    faturas_mes = []
    for c in cartoes_db:
        cid = c["id"]
        # Lançamentos avulsos deste cartão que vencem neste mês
        cursor.execute("""SELECT COALESCE(SUM(CASE WHEN tipo IN ('Estorno', 'Pagamento avulso')
            THEN -valor ELSE valor END), 0.0)
            FROM lancamentos WHERE cartao_id = ? AND mes_vencimento = ?;""", (cid, ano_mes))
        v_avulsos = float(cursor.fetchone()[0])

        # Parcelas deste cartão que vencem neste mês
        cursor.execute("""
            SELECT COALESCE(SUM(p.valor), 0.0)
            FROM parcelas_detalhe p
            JOIN compras_parceladas cp ON p.compra_id = cp.id
            WHERE cp.cartao_id = ? AND p.ano_mes = ? AND p.status = 'Pendente';
        """, (cid, ano_mes))
        v_parc = float(cursor.fetchone()[0])

        # Recorrentes ativos neste cartão
        v_rec = 0.0
        for rec in recorrentes_ativos_mes:
            if rec["cartao_id"] == cid and not rec["lancamento_id"]:
                v_rec += float(rec["valor_mensal"])

        tot_cartao = round(v_avulsos + v_parc + v_rec, 2)
        if tot_cartao > 0:
            faturas_mes.append({
                "cartao_id": cid,
                "cartao_nome": c["nome"],
                "cartao_cor": c["cor"] or "#3b82f6",
                "total": tot_cartao,
                "avulsos": v_avulsos,
                "parcelas": v_parc,
                "recorrentes": v_rec
            })

    # Dados para gráfico de pizza/donut de categorias (apenas categorias com gasto > 0)
    grafico_categorias = {
        "labels": [c["categoria"] for c in categorias_dashboard if c["gasto_total"] > 0],
        "valores": [c["gasto_total"] for c in categorias_dashboard if c["gasto_total"] > 0],
        "cores": [c["cor"] for c in categorias_dashboard if c["gasto_total"] > 0]
    }

    conn.close()

    # Formatação de mês para exibição amigável
    try:
        dt_obj = datetime.strptime(ano_mes, "%Y-%m")
        meses_pt = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
        nome_mes_extenso = f"{meses_pt[dt_obj.month - 1]} de {dt_obj.year}"
    except Exception:
        nome_mes_extenso = ano_mes

    return {
        "ano_mes": ano_mes,
        "nome_mes_extenso": nome_mes_extenso,
        "renda_total": renda_total,
        "limite_total_estipulado": limite_total_estipulado,
        "total_avulsos": total_avulsos,
        "total_parcelas": total_parcelas,
        "total_recorrentes": total_recorrentes,
        "total_gastos": total_gastos,
        "saldo_liquido": saldo_liquido,
        "percentual_limite": pct_limite_global,
        "categorias": categorias_lista,
        "categorias_dashboard": categorias_dashboard,
        "faturas_cartoes": faturas_mes,
        "lancamentos_mes": lancamentos_mes,
        "parcelas_mes": parcelas_mes,
        "recorrentes_mes": recorrentes_ativos_mes,
        "grafico_categorias": grafico_categorias
    }

def get_visao_anual(ano):
    """
    Retorna a matriz comparativa e dados de gráfico para os 12 meses do ano especificado.
    """
    meses = [f"{ano}-{m:02d}" for m in range(1, 13)]
    meses_abrev = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]

    limites = get_limites_categoria()
    categorias = [l["categoria"] for l in limites]
    categorias_cor = {l["categoria"]: l["cor"] for l in limites}

    # Inicializar estrutura de dados
    dados_categoria_mensal = {cat: [0.0] * 12 for cat in categorias}
    gastos_totais_mensais = [0.0] * 12
    renda_mensal_lista = [0.0] * 12
    saldo_liquido_mensal = [0.0] * 12

    for idx, ano_mes in enumerate(meses):
        resumo = get_resumo_mensal(ano_mes)
        gastos_totais_mensais[idx] = resumo["total_gastos"]
        saldo_liquido_mensal[idx] = resumo["saldo_liquido"]
        renda_mensal_lista[idx] = resumo["renda_total"]

        for cat_info in resumo["categorias"]:
            cat = cat_info["categoria"]
            if cat in dados_categoria_mensal:
                dados_categoria_mensal[cat][idx] = cat_info["gasto_total"]

    # Calcular totais anuais por categoria e totais gerais
    tabela_anual = []
    total_geral_ano = sum(gastos_totais_mensais)
    for cat in categorias:
        valores_meses = dados_categoria_mensal[cat]
        tot_cat = sum(valores_meses)
        media_cat = round(tot_cat / 12, 2)
        pct_geral = round((tot_cat / total_geral_ano * 100), 1) if total_geral_ano > 0 else 0.0
        tabela_anual.append({
            "categoria": cat,
            "cor": categorias_cor.get(cat, "#6b7280"),
            "meses": valores_meses,
            "total_ano": round(tot_cat, 2),
            "media_mensal": media_cat,
            "percentual_total": pct_geral
        })

    # Ordenar tabela anual pelas categorias de maior gasto
    tabela_anual.sort(key=lambda x: x["total_ano"], reverse=True)

    # Gráfico de categorias empilhadas ou agrupadas
    datasets_categorias = []
    for cat in categorias:
        tot = sum(dados_categoria_mensal[cat])
        if tot > 0:
            datasets_categorias.append({
                "label": cat,
                "data": dados_categoria_mensal[cat],
                "backgroundColor": categorias_cor.get(cat, "#6b7280"),
            })

    return {
        "ano": ano,
        "meses_labels": meses_abrev,
        "tabela": tabela_anual,
        "gastos_totais_mensais": gastos_totais_mensais,
        "renda_mensal_lista": renda_mensal_lista,
        "renda_media_mensal": round(sum(renda_mensal_lista) / 12, 2),
        "saldo_liquido_mensal": saldo_liquido_mensal,
        "total_anual_gastos": round(total_geral_ano, 2),
        "total_anual_renda": round(sum(renda_mensal_lista), 2),
        "saldo_anual": round(sum(renda_mensal_lista) - total_geral_ano, 2),
        "media_mensal_gastos": round(total_geral_ano / 12, 2),
        "datasets_categorias": datasets_categorias
    }

# ----------------- OPERAÇÕES CRUD -----------------

def add_lancamento(data_compra, descricao, categoria, valor, observacao, metodo_pagamento, cartao_id=None, tipo="Despesa"):
    """Insere um novo gasto avulso calculando automaticamente o mês e a fatura."""
    conn = get_db_connection()
    cursor = conn.cursor()

    ano_mes = data_compra[:7]
    fatura_mes = None
    mes_vencimento = ano_mes
    data_vencimento = data_compra

    if tipo not in {"Despesa", "Estorno", "Pagamento avulso"}:
        raise ValueError("Selecione um tipo de lançamento válido.")
    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id:
            conn.close()
            raise ValueError("Selecione o cartão de crédito utilizado.")
        cursor.execute(
            "SELECT fechamento_dia, vencimento_dia FROM cartoes WHERE id = ? AND ativo = 1;",
            (cartao_id,),
        )
        crow = cursor.fetchone()
        if not crow:
            conn.close()
            raise ValueError("O cartão selecionado não existe ou está inativo.")
        fatura_mes, mes_vencimento, data_vencimento = calcular_fatura_e_vencimento(
            data_compra, crow["fechamento_dia"], crow["vencimento_dia"]
        )
    elif metodo_pagamento not in {"Cartão de Débito", "Pix", "Dinheiro", "Conta Corrente"}:
        conn.close()
        raise ValueError("Selecione um método de pagamento válido.")
    else:
        cartao_id = None

    cursor.execute("""
        INSERT INTO lancamentos (data, ano_mes, descricao, categoria, valor, observacao, metodo_pagamento, cartao_id, fatura_mes, mes_vencimento, data_vencimento, tipo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, (data_compra, ano_mes, descricao, categoria, valor, observacao, metodo_pagamento, cartao_id, fatura_mes, mes_vencimento, data_vencimento, tipo))

    conn.commit()
    conn.close()

def update_lancamento(lancamento_id, data_compra, descricao, categoria, valor, observacao, metodo_pagamento, cartao_id=None, tipo="Despesa"):
    """Atualiza um gasto avulso recalculando fatura e vencimentos."""
    conn = get_db_connection()
    cursor = conn.cursor()

    ano_mes = data_compra[:7]
    fatura_mes = None
    mes_vencimento = ano_mes
    data_vencimento = data_compra

    if tipo not in {"Despesa", "Estorno", "Pagamento avulso"}:
        raise ValueError("Selecione um tipo de lançamento válido.")
    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id:
            conn.close()
            raise ValueError("Selecione o cartão de crédito utilizado.")
        cursor.execute(
            "SELECT fechamento_dia, vencimento_dia FROM cartoes WHERE id = ? AND ativo = 1;",
            (cartao_id,),
        )
        crow = cursor.fetchone()
        if not crow:
            conn.close()
            raise ValueError("O cartão selecionado não existe ou está inativo.")
        fatura_mes, mes_vencimento, data_vencimento = calcular_fatura_e_vencimento(
            data_compra, crow["fechamento_dia"], crow["vencimento_dia"]
        )
    elif metodo_pagamento not in {"Cartão de Débito", "Pix", "Dinheiro", "Conta Corrente"}:
        conn.close()
        raise ValueError("Selecione um método de pagamento válido.")
    else:
        cartao_id = None

    cursor.execute("""
        UPDATE lancamentos
        SET data = ?, ano_mes = ?, descricao = ?, categoria = ?, valor = ?, observacao = ?,
            metodo_pagamento = ?, cartao_id = ?, fatura_mes = ?, mes_vencimento = ?, data_vencimento = ?, tipo = ?
        WHERE id = ?;
    """, (data_compra, ano_mes, descricao, categoria, valor, observacao, metodo_pagamento, cartao_id, fatura_mes, mes_vencimento, data_vencimento, tipo, lancamento_id))

    conn.commit()
    conn.close()

def delete_lancamento(lancamento_id):
    """Remove um lançamento e reabre o pagamento vinculado, se houver."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute("""
            UPDATE parcelas_detalhe
            SET status = 'Pendente', metodo_pagamento_pago = NULL,
                cartao_id_pago = NULL, lancamento_id = NULL
            WHERE lancamento_id = ?;
        """, (lancamento_id,))
        cursor.execute("""
            UPDATE recorrentes_status_mes
            SET pago = 0, metodo_pagamento_pago = NULL,
                cartao_id_pago = NULL, lancamento_id = NULL
            WHERE lancamento_id = ?;
        """, (lancamento_id,))
        cursor.execute("DELETE FROM lancamentos WHERE id = ?;", (lancamento_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def _inserir_lancamento(
    cursor, data_compra, descricao, categoria, valor, observacao,
    metodo_pagamento, cartao_id=None,
):
    ano_mes = data_compra[:7]
    fatura_mes = None
    mes_vencimento = ano_mes
    data_vencimento = data_compra
    if metodo_pagamento not in {
        "Cartão de Débito", "Pix", "Dinheiro", "Conta Corrente", "Cartão de Crédito"
    }:
        raise ValueError("Selecione um método de pagamento válido.")
    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id:
            raise ValueError("Selecione o cartão de crédito utilizado.")
        cursor.execute(
            "SELECT fechamento_dia, vencimento_dia FROM cartoes WHERE id = ? AND ativo = 1;",
            (cartao_id,),
        )
        cartao = cursor.fetchone()
        if not cartao:
            raise ValueError("O cartão selecionado não existe ou está inativo.")
        fatura_mes, mes_vencimento, data_vencimento = calcular_fatura_e_vencimento(
            data_compra, cartao["fechamento_dia"], cartao["vencimento_dia"]
        )
    else:
        cartao_id = None
    cursor.execute("""
        INSERT INTO lancamentos (
            data, ano_mes, descricao, categoria, valor, observacao,
            metodo_pagamento, cartao_id, fatura_mes, mes_vencimento, data_vencimento
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, (
        data_compra, ano_mes, descricao, categoria, valor, observacao,
        metodo_pagamento, cartao_id, fatura_mes, mes_vencimento, data_vencimento,
    ))
    return cursor.lastrowid, cartao_id

def registrar_pagamento_parcela(parcela_id, metodo_pagamento, cartao_id=None):
    """Marca a parcela como paga e vincula o lançamento gerado, sem duplicação."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute("""
            SELECT p.*, c.descricao, c.categoria, c.metodo_pagamento AS compra_metodo,
                   c.cartao_id AS compra_cartao_id
            FROM parcelas_detalhe p
            JOIN compras_parceladas c ON c.id = p.compra_id
            WHERE p.id = ?;
        """, (parcela_id,))
        parcela = cursor.fetchone()
        if not parcela:
            raise ValueError("A parcela selecionada não existe.")
        if parcela["status"] == "Pago":
            raise ValueError("Esta parcela já foi marcada como paga.")
        if parcela["compra_metodo"] == "Cartão de Crédito":
            cursor.execute("""
                UPDATE parcelas_detalhe
                SET status = 'Pago', metodo_pagamento_pago = ?, cartao_id_pago = NULL,
                    lancamento_id = NULL
                WHERE id = ? AND status != 'Pago';
            """, (metodo_pagamento, parcela_id))
            if cursor.rowcount != 1:
                raise ValueError("Esta parcela já foi marcada como paga.")
            conn.commit()
            return
        data_pagamento = parcela["data_vencimento"] or date.today().isoformat()
        lancamento_id, cartao_usado = _inserir_lancamento(
            cursor, data_pagamento, parcela["descricao"], parcela["categoria"],
            float(parcela["valor"]), f"Pagamento da parcela {parcela['numero_parcela']}/"
            f"{parcela['total_parcelas']} da compra parcelada #{parcela['compra_id']}.",
            metodo_pagamento, cartao_id,
        )
        cursor.execute("""
            UPDATE parcelas_detalhe
            SET status = 'Pago', metodo_pagamento_pago = ?, cartao_id_pago = ?,
                lancamento_id = ?
            WHERE id = ? AND status != 'Pago';
        """, (metodo_pagamento, cartao_usado, lancamento_id, parcela_id))
        if cursor.rowcount != 1:
            raise ValueError("Esta parcela já foi marcada como paga.")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def desfazer_pagamento_parcela(parcela_id):
    """Reverte o status da parcela e exclui o lançamento que registrou seu pagamento."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute(
            "SELECT status, lancamento_id FROM parcelas_detalhe WHERE id = ?;",
            (parcela_id,),
        )
        parcela = cursor.fetchone()
        if not parcela:
            raise ValueError("A parcela selecionada não existe.")
        if parcela["status"] != "Pago":
            raise ValueError("Esta parcela já está pendente.")
        if parcela["lancamento_id"]:
            cursor.execute(
                "DELETE FROM lancamentos WHERE id = ?;",
                (parcela["lancamento_id"],),
            )
        cursor.execute("""
            UPDATE parcelas_detalhe
            SET status = 'Pendente', metodo_pagamento_pago = NULL,
                cartao_id_pago = NULL, lancamento_id = NULL
            WHERE id = ?;
        """, (parcela_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def registrar_pagamento_recorrente(recorrente_id, ano_mes, metodo_pagamento, cartao_id=None):
    """Registra um pagamento mensal recorrente e seu lançamento associado."""
    try:
        ano, mes = (int(parte) for parte in ano_mes.split("-"))
        if date(ano, mes, 1).strftime("%Y-%m") != ano_mes:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Selecione um mês válido.") from None

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute("""
            SELECT r.*, COALESCE(s.ativo, r.ativo_padrao) AS status_mes,
                   COALESCE(s.pago, 0) AS pago, s.lancamento_id
            FROM gastos_recorrentes r
            LEFT JOIN recorrentes_status_mes s
                ON s.recorrente_id = r.id AND s.ano_mes = ?
            WHERE r.id = ?;
        """, (ano_mes, recorrente_id))
        recorrente = cursor.fetchone()
        if not recorrente:
            raise ValueError("A despesa recorrente selecionada não existe.")
        if recorrente["status_mes"] != 1:
            raise ValueError("Ative esta despesa no mês selecionado antes de registrá-la como paga.")
        if recorrente["pago"] or recorrente["lancamento_id"]:
            raise ValueError("Esta despesa já foi marcada como paga neste mês.")
        dia = min(
            int(recorrente["dia_cobranca"] or 1),
            calendar.monthrange(ano, mes)[1],
        )
        data_pagamento = date(ano, mes, dia).isoformat()
        lancamento_id, cartao_usado = _inserir_lancamento(
            cursor, data_pagamento, recorrente["descricao"], recorrente["categoria"],
            float(recorrente["valor_mensal"]),
            f"Pagamento recorrente de {ano_mes} (cadastro #{recorrente_id}).",
            metodo_pagamento, cartao_id,
        )
        cursor.execute("""
            INSERT INTO recorrentes_status_mes (
                recorrente_id, ano_mes, ativo, pago, metodo_pagamento_pago,
                cartao_id_pago, lancamento_id
            ) VALUES (?, ?, 1, 1, ?, ?, ?)
            ON CONFLICT(recorrente_id, ano_mes) DO UPDATE SET
                pago = 1, metodo_pagamento_pago = excluded.metodo_pagamento_pago,
                cartao_id_pago = excluded.cartao_id_pago,
                lancamento_id = excluded.lancamento_id;
        """, (
            recorrente_id, ano_mes, metodo_pagamento, cartao_usado, lancamento_id,
        ))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def desfazer_pagamento_recorrente(recorrente_id, ano_mes):
    """Reverte o pagamento recorrente do mês e exclui seu lançamento associado."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute("""
            SELECT pago, lancamento_id FROM recorrentes_status_mes
            WHERE recorrente_id = ? AND ano_mes = ?;
        """, (recorrente_id, ano_mes))
        pagamento = cursor.fetchone()
        if not pagamento or not pagamento["pago"]:
            raise ValueError("Esta despesa ainda não foi marcada como paga neste mês.")
        if pagamento["lancamento_id"]:
            cursor.execute(
                "DELETE FROM lancamentos WHERE id = ?;",
                (pagamento["lancamento_id"],),
            )
        cursor.execute("""
            UPDATE recorrentes_status_mes
            SET pago = 0, metodo_pagamento_pago = NULL,
                cartao_id_pago = NULL, lancamento_id = NULL
            WHERE recorrente_id = ? AND ano_mes = ?;
        """, (recorrente_id, ano_mes))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def importar_lancamentos(registros):
    """Insere todos os registros já validados em uma única transação."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        lancamentos_ids = []
        for registro in registros:
            lancamento_id, _ = _inserir_lancamento(
                cursor, registro["data"], registro["descricao"],
                registro["categoria"], registro["valor"],
                registro.get("observacao", "Importado de planilha Excel"),
                registro["metodo_pagamento"], registro.get("cartao_id"),
            )
            lancamentos_ids.append(lancamento_id)
        conn.commit()
        return lancamentos_ids
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def add_compra_parcelada(descricao, data_compra, valor_total, entrada, num_parcelas, categoria, metodo_pagamento, cartao_id, observacao=""):
    """Insere compra parcelada e projeta todas as parcelas."""
    conn = get_db_connection()
    cursor = conn.cursor()

    valor_financ = valor_total - entrada
    if num_parcelas <= 0:
        num_parcelas = 1
    valor_parcela = round(valor_financ / num_parcelas, 2)

    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id:
            conn.close()
            raise ValueError("Selecione o cartão de crédito utilizado.")
        cursor.execute(
            "SELECT fechamento_dia, vencimento_dia FROM cartoes WHERE id = ? AND ativo = 1;",
            (cartao_id,),
        )
        crow = cursor.fetchone()
        if not crow:
            conn.close()
            raise ValueError("O cartão selecionado não existe ou está inativo.")
        _, mes_inicio, _ = calcular_fatura_e_vencimento(
            data_compra, crow["fechamento_dia"], crow["vencimento_dia"]
        )
    else:
        cartao_id = None
        mes_inicio = data_compra[:7]

    dt_fim = add_months(datetime.strptime(mes_inicio + "-01", "%Y-%m-%d").date(), num_parcelas - 1)
    mes_fim = dt_fim.strftime("%Y-%m")

    cursor.execute("""
        INSERT INTO compras_parceladas (descricao, data_compra, valor_total, entrada, num_parcelas, valor_parcela, categoria, metodo_pagamento, cartao_id, mes_inicio, mes_fim, observacao)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
    """, (descricao, data_compra, valor_total, entrada, num_parcelas, valor_parcela, categoria, metodo_pagamento, cartao_id, mes_inicio, mes_fim, observacao))

    compra_id = cursor.lastrowid
    if metodo_pagamento == "Cartão de Crédito" and entrada > 0:
        cursor.execute(
            "UPDATE compras_parceladas SET entrada_paga = 0 WHERE id = ?;",
            (compra_id,),
        )
    gerar_parcelas_compra(cursor, compra_id, data_compra, valor_total, entrada, num_parcelas, cartao_id)

    # Se houve entrada em dinheiro/conta corrente, opcionalmente registrar lançamento avulso no dia
    if entrada > 0 and metodo_pagamento != "Cartão de Crédito":
        cursor.execute("""
            INSERT INTO lancamentos (data, ano_mes, descricao, categoria, valor, observacao, metodo_pagamento, mes_vencimento, data_vencimento)
            VALUES (?, ?, ?, ?, ?, ?, 'Cartão de Débito', ?, ?);
        """, (data_compra, data_compra[:7], f"Entrada: {descricao}", categoria, entrada, f"Entrada da compra parcelada #{compra_id}", data_compra[:7], data_compra))

    conn.commit()
    conn.close()

def update_compra_parcelada(
    compra_id, descricao, data_compra, valor_total, entrada, num_parcelas,
    categoria, metodo_pagamento, cartao_id=None, observacao="",
):
    """Atualiza o cadastro e a projeção das parcelas sem perder pagamentos."""
    descricao = str(descricao or "").strip()
    observacao = str(observacao or "").strip()
    try:
        data_compra_date = datetime.strptime(data_compra, "%Y-%m-%d").date()
        if data_compra_date.isoformat() != data_compra:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Informe uma data de compra válida.") from None

    valor_total = round(float(valor_total), 2)
    entrada = round(float(entrada), 2)
    num_parcelas = int(num_parcelas)
    if not descricao or valor_total <= 0 or entrada < 0 or entrada >= valor_total:
        raise ValueError("Informe uma descrição, valor total e entrada válidos.")
    if not 1 <= num_parcelas <= 72:
        raise ValueError("O número de parcelas deve estar entre 1 e 72.")
    if metodo_pagamento not in {"Cartão de Crédito", "Boleto / Carnê", "Outro"}:
        raise ValueError("Selecione um método de pagamento válido.")

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute(
            "SELECT * FROM compras_parceladas WHERE id = ?;",
            (compra_id,),
        )
        compra = cursor.fetchone()
        if not compra:
            raise ValueError("A compra parcelada selecionada não existe.")

        if metodo_pagamento == "Cartão de Crédito":
            if not cartao_id:
                raise ValueError("Selecione o cartão de crédito utilizado.")
            cursor.execute(
                "SELECT fechamento_dia, vencimento_dia FROM cartoes "
                "WHERE id = ? AND ativo = 1;",
                (cartao_id,),
            )
            cartao = cursor.fetchone()
            if not cartao:
                raise ValueError("O cartão selecionado não existe ou está inativo.")
            _, mes_inicio, _ = calcular_fatura_e_vencimento(
                data_compra, cartao["fechamento_dia"], cartao["vencimento_dia"]
            )
        else:
            cartao_id = None
            cartao = None
            mes_inicio = data_compra[:7]

        mes_fim = add_months(
            datetime.strptime(f"{mes_inicio}-01", "%Y-%m-%d").date(),
            num_parcelas - 1,
        ).strftime("%Y-%m")

        cursor.execute(
            "SELECT * FROM parcelas_detalhe WHERE compra_id = ? "
            "ORDER BY numero_parcela;",
            (compra_id,),
        )
        parcelas_existentes = cursor.fetchall()
        possui_parcela_paga = any(
            parcela["status"] == "Pago" for parcela in parcelas_existentes
        )
        campos_cronograma_alterados = (
            compra["data_compra"] != data_compra
            or round(float(compra["valor_total"]), 2) != valor_total
            or round(float(compra["entrada"]), 2) != entrada
            or int(compra["num_parcelas"]) != num_parcelas
            or compra["metodo_pagamento"] != metodo_pagamento
            or compra["cartao_id"] != cartao_id
        )
        if possui_parcela_paga and campos_cronograma_alterados:
            raise ValueError(
                "Esta compra já tem parcelas pagas. Desfaça os pagamentos antes "
                "de alterar valores, data, quantidade ou método do parcelamento."
            )

        cursor.execute("""
            UPDATE compras_parceladas
            SET descricao = ?, data_compra = ?, valor_total = ?, entrada = ?,
                num_parcelas = ?, valor_parcela = ?, categoria = ?,
                metodo_pagamento = ?, cartao_id = ?, mes_inicio = ?, mes_fim = ?,
                observacao = ?, entrada_paga = ?
            WHERE id = ?;
        """, (
            descricao, data_compra, valor_total, entrada, num_parcelas,
            round((valor_total - entrada) / num_parcelas, 2), categoria,
            metodo_pagamento, cartao_id, mes_inicio, mes_fim, observacao,
            0 if metodo_pagamento == "Cartão de Crédito" and entrada > 0 else 1,
            compra_id,
        ))

        cursor.execute("""
            UPDATE lancamentos
            SET descricao = ?, categoria = ?
            WHERE id IN (
                SELECT lancamento_id FROM parcelas_detalhe
                WHERE compra_id = ? AND lancamento_id IS NOT NULL
            );
        """, (descricao, categoria, compra_id))

        marcador_entrada = f"Entrada da compra parcelada #{compra_id}"
        cursor.execute(
            "SELECT id FROM lancamentos WHERE observacao = ?;",
            (marcador_entrada,),
        )
        lancamento_entrada = cursor.fetchone()
        if entrada > 0 and metodo_pagamento != "Cartão de Crédito":
            if lancamento_entrada:
                cursor.execute("""
                    UPDATE lancamentos
                    SET data = ?, ano_mes = ?, descricao = ?, categoria = ?,
                        valor = ?, metodo_pagamento = 'Cartão de Débito',
                        cartao_id = NULL, fatura_mes = NULL,
                        mes_vencimento = ?, data_vencimento = ?
                    WHERE id = ?;
                """, (
                    data_compra, data_compra[:7], f"Entrada: {descricao}",
                    categoria, entrada, data_compra[:7], data_compra,
                    lancamento_entrada["id"],
                ))
            else:
                cursor.execute("""
                    INSERT INTO lancamentos (
                        data, ano_mes, descricao, categoria, valor, observacao,
                        metodo_pagamento, mes_vencimento, data_vencimento
                    ) VALUES (?, ?, ?, ?, ?, ?, 'Cartão de Débito', ?, ?);
                """, (
                    data_compra, data_compra[:7], f"Entrada: {descricao}",
                    categoria, entrada, marcador_entrada, data_compra[:7],
                    data_compra,
                ))
        elif lancamento_entrada:
            cursor.execute(
                "DELETE FROM lancamentos WHERE id = ?;",
                (lancamento_entrada["id"],),
            )

        if not possui_parcela_paga:
            valor_financiado = valor_total - entrada
            valor_parcela = round(valor_financiado / num_parcelas, 2)
            parcelas_existentes_por_numero = {
                parcela["numero_parcela"]: parcela
                for parcela in parcelas_existentes
            }
            quantidade_anterior = int(compra["num_parcelas"])
            for numero in range(1, num_parcelas + 1):
                parcela_base = add_months(data_compra_date, numero - 1)
                parcela_base_str = parcela_base.isoformat()
                if cartao:
                    _, ano_mes, data_vencimento = calcular_fatura_e_vencimento(
                        parcela_base_str,
                        cartao["fechamento_dia"],
                        cartao["vencimento_dia"],
                    )
                else:
                    ano_mes = parcela_base.strftime("%Y-%m")
                    data_vencimento = parcela_base_str
                valor_atual = (
                    round(
                        valor_financiado - valor_parcela * (num_parcelas - 1),
                        2,
                    )
                    if numero == num_parcelas
                    else valor_parcela
                )
                parcela_existente = parcelas_existentes_por_numero.get(numero)
                if parcela_existente:
                    cursor.execute("""
                        UPDATE parcelas_detalhe
                        SET total_parcelas = ?, ano_mes = ?, valor = ?,
                            data_vencimento = ?
                        WHERE id = ? AND status != 'Pago';
                    """, (
                        num_parcelas, ano_mes, valor_atual, data_vencimento,
                        parcela_existente["id"],
                    ))
                elif numero > quantidade_anterior:
                    cursor.execute("""
                        INSERT INTO parcelas_detalhe (
                            compra_id, numero_parcela, total_parcelas, ano_mes,
                            valor, data_vencimento, status
                        ) VALUES (?, ?, ?, ?, ?, ?, 'Pendente');
                    """, (
                        compra_id, numero, num_parcelas, ano_mes,
                        valor_atual, data_vencimento,
                    ))

            cursor.execute("""
                DELETE FROM parcelas_detalhe
                WHERE compra_id = ? AND numero_parcela > ? AND status != 'Pago';
            """, (compra_id, num_parcelas))

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def delete_compra_parcelada(compra_id):
    """Remove uma compra parcelada e todas as suas parcelas."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM compras_parceladas WHERE id = ?;", (compra_id,))
    conn.commit()
    conn.close()

def excluir_dados_periodo(tipo, referencia):
    """Remove lançamentos e parcelas com datas dentro do período selecionado."""
    if tipo not in {"dia", "semana", "mes", "ano"}:
        raise ValueError("Selecione um período válido.")

    try:
        if tipo == "dia":
            inicio = date.fromisoformat(referencia)
            if inicio.isoformat() != referencia:
                raise ValueError
            fim = inicio
        elif tipo == "semana":
            inicio = date.fromisoformat(referencia)
            if inicio.isoformat() != referencia:
                raise ValueError
            inicio -= timedelta(days=inicio.weekday())
            fim = inicio + timedelta(days=6)
        elif tipo == "mes":
            inicio = date.fromisoformat(f"{referencia}-01")
            if inicio.strftime("%Y-%m") != referencia:
                raise ValueError
            fim = date(inicio.year, inicio.month, calendar.monthrange(inicio.year, inicio.month)[1])
        elif tipo == "ano":
            if len(referencia) != 4 or not referencia.isdigit():
                raise ValueError
            ano = int(referencia)
            if not 1 <= ano <= 9999:
                raise ValueError
            inicio = date(ano, 1, 1)
            fim = date(ano, 12, 31)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Informe uma data válida para o período selecionado.") from None

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM lancamentos WHERE data BETWEEN ? AND ?;",
            (inicio.isoformat(), fim.isoformat()),
        )
        lancamentos_excluidos = cursor.rowcount
        cursor.execute(
            "DELETE FROM parcelas_detalhe WHERE data_vencimento BETWEEN ? AND ?;",
            (inicio.isoformat(), fim.isoformat()),
        )
        parcelas_excluidas = cursor.rowcount
        cursor.execute("""
            DELETE FROM compras_parceladas
            WHERE NOT EXISTS (
                SELECT 1 FROM parcelas_detalhe
                WHERE parcelas_detalhe.compra_id = compras_parceladas.id
            );
        """)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "lancamentos": lancamentos_excluidos,
        "parcelas": parcelas_excluidas,
        "inicio": inicio,
        "fim": fim,
    }

def excluir_todos_dados():
    """Apaga os dados financeiros e restaura configurações iniciais sem valores pessoais."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        for tabela in (
            "recorrentes_status_mes",
            "parcelas_detalhe",
            "lancamentos",
            "compras_parceladas",
            "gastos_recorrentes",
            "cartoes",
            "rendas_anuais",
            "rendas_mensais",
            "configuracoes",
            "limites_categoria",
        ):
            cursor.execute(f"DELETE FROM {tabela};")

        ano_atual = date.today().year
        cursor.execute("""
            INSERT INTO configuracoes (
                id, salario, outras_rendas, saldo_conta_corrente, valor_investido,
                data_atualizacao, ano_ativo, formato_data
            ) VALUES (1, 0, 0, 0, 0, datetime('now', 'localtime'), ?, 'dd/mm/aaaa');
        """, (ano_atual,))
        cursor.execute("""
            INSERT INTO rendas_anuais (
                ano, salario_mensal, outras_rendas_mensais, data_atualizacao
            ) VALUES (?, 0, 0, datetime('now', 'localtime'));
        """, (ano_atual,))
        cursor.executemany("""
            INSERT INTO limites_categoria (categoria, limite_mensal, icone, cor)
            VALUES (?, 0, ?, ?);
        """, [(categoria, icone, cor) for categoria, _, icone, cor in CATEGORIAS_PADRAO])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def get_compras_parceladas():
    """Retorna todas as compras parceladas com resumo de quitação."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT cp.*, ct.nome as cartao_nome, ct.cor as cartao_cor,
               lim.cor as categoria_cor, lim.icone as categoria_icone,
               (SELECT COUNT(*) FROM parcelas_detalhe pd WHERE pd.compra_id = cp.id AND pd.status = 'Pago') as parcelas_pagas,
               (SELECT COALESCE(SUM(pd.valor), 0.0) FROM parcelas_detalhe pd WHERE pd.compra_id = cp.id AND pd.status = 'Pago') as valor_pago
        FROM compras_parceladas cp
        LEFT JOIN cartoes ct ON cp.cartao_id = ct.id
        LEFT JOIN limites_categoria lim ON cp.categoria = lim.categoria
        ORDER BY cp.data_compra DESC;
    """)
    compras = [dict(r) for r in cursor.fetchall()]

    for c in compras:
        compra_id = c["id"]
        cursor.execute("SELECT * FROM parcelas_detalhe WHERE compra_id = ? ORDER BY numero_parcela ASC;", (compra_id,))
        c["parcelas"] = [dict(p) for p in cursor.fetchall()]

    conn.close()
    return compras

def add_gasto_recorrente(
    descricao, valor_mensal, categoria, dia_cobranca, metodo_pagamento,
    cartao_id=None, mes_inicio=None,
):
    """Cadastra novo gasto recorrente / assinatura."""
    mes_inicio = mes_inicio or date.today().strftime("%Y-%m")
    try:
        ano, mes = (int(parte) for parte in mes_inicio.split("-"))
        if date(ano, mes, 1).strftime("%Y-%m") != mes_inicio:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Selecione o mês de início da recorrência.") from None

    conn = get_db_connection()
    cursor = conn.cursor()
    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id or not cursor.execute(
            "SELECT 1 FROM cartoes WHERE id = ? AND ativo = 1;", (cartao_id,)
        ).fetchone():
            conn.close()
            raise ValueError("Selecione um cartão de crédito ativo.")
    else:
        cartao_id = None
    cursor.execute("""
        INSERT INTO gastos_recorrentes (
            descricao, valor_mensal, categoria, dia_cobranca,
            metodo_pagamento, cartao_id, ativo_padrao, mes_inicio
        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?);
    """, (
        descricao, valor_mensal, categoria, dia_cobranca,
        metodo_pagamento, cartao_id, mes_inicio,
    ))
    conn.commit()
    conn.close()

def update_gasto_recorrente(recorrente_id, descricao, valor_mensal, categoria, dia_cobranca, metodo_pagamento, cartao_id=None):
    """Atualiza dados de uma assinatura ou gasto recorrente."""
    conn = get_db_connection()
    cursor = conn.cursor()
    if metodo_pagamento == "Cartão de Crédito":
        if not cartao_id or not cursor.execute(
            "SELECT 1 FROM cartoes WHERE id = ? AND ativo = 1;", (cartao_id,)
        ).fetchone():
            conn.close()
            raise ValueError("Selecione um cartão de crédito ativo.")
    else:
        cartao_id = None
    cursor.execute("""
        UPDATE gastos_recorrentes
        SET descricao = ?, valor_mensal = ?, categoria = ?, dia_cobranca = ?, metodo_pagamento = ?, cartao_id = ?
        WHERE id = ?;
    """, (descricao, valor_mensal, categoria, dia_cobranca, metodo_pagamento, cartao_id, recorrente_id))
    conn.commit()
    conn.close()

def delete_gasto_recorrente(recorrente_id):
    """Remove um gasto recorrente."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM gastos_recorrentes WHERE id = ?;", (recorrente_id,))
    conn.commit()
    conn.close()

def get_gastos_recorrentes_ano(ano):
    """Retorna recorrências com o status ativo/pago de cada mês do ano."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.*, ct.nome AS cartao_nome, ct.cor AS cartao_cor,
               lim.cor AS categoria_cor, lim.icone AS categoria_icone,
               COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) AS mes_inicio,
               s.ano_mes, s.ativo AS ativo_mes, s.pago
        FROM gastos_recorrentes r
        LEFT JOIN cartoes ct ON r.cartao_id = ct.id
        LEFT JOIN limites_categoria lim ON r.categoria = lim.categoria
        LEFT JOIN recorrentes_status_mes s
            ON s.recorrente_id = r.id AND s.ano_mes BETWEEN ? AND ?
        ORDER BY r.dia_cobranca ASC, r.descricao ASC;
    """, (f"{ano:04d}-01", f"{ano:04d}-12"))
    recorrentes = {}
    for row in cursor.fetchall():
        item = dict(row)
        item_id = item["id"]
        if item_id not in recorrentes:
            recorrentes[item_id] = item
            recorrentes[item_id]["status_meses"] = {}
        if item["ano_mes"]:
            recorrentes[item_id]["status_meses"][item["ano_mes"]] = {
                "ativo": bool(item["ativo_mes"]),
                "pago": bool(item["pago"]),
            }
    conn.close()

    for item in recorrentes.values():
        item.pop("ano_mes", None)
        item.pop("ativo_mes", None)
        item.pop("pago", None)
    return list(recorrentes.values())

def get_pagamentos_recorrentes_pendentes(data_limite=None):
    """Lista cobranças ativas já vencidas que ainda não foram confirmadas."""
    data_limite = data_limite or date.today()
    ano_limite, mes_limite = data_limite.year, data_limite.month
    limite_ano_mes = f"{ano_limite:04d}-{mes_limite:02d}"

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.*, ct.nome AS cartao_nome, ct.cor AS cartao_cor,
               lim.cor AS categoria_cor, lim.icone AS categoria_icone,
               COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) AS mes_inicio
        FROM gastos_recorrentes r
        LEFT JOIN cartoes ct ON r.cartao_id = ct.id
        LEFT JOIN limites_categoria lim ON r.categoria = lim.categoria
        WHERE COALESCE(r.mes_inicio, substr(r.created_at, 1, 7)) <= ?
        ORDER BY r.dia_cobranca ASC, r.descricao ASC;
    """, (limite_ano_mes,))
    recorrentes = [dict(row) for row in cursor.fetchall()]
    cursor.execute("""
        SELECT recorrente_id, ano_mes, ativo, pago
        FROM recorrentes_status_mes
        WHERE ano_mes <= ?;
    """, (limite_ano_mes,))
    status = {
        (row["recorrente_id"], row["ano_mes"]): {
            "ativo": bool(row["ativo"]),
            "pago": bool(row["pago"]),
        }
        for row in cursor.fetchall()
    }
    conn.close()

    pendentes = []
    for recorrente in recorrentes:
        try:
            inicio = date.fromisoformat(f"{recorrente['mes_inicio']}-01")
        except (TypeError, ValueError):
            raise ValueError(
                f"Data de cadastro inválida para a recorrência #{recorrente['id']}."
            ) from None
        ano, mes = inicio.year, inicio.month
        while (ano, mes) <= (ano_limite, mes_limite):
            ano_mes = f"{ano:04d}-{mes:02d}"
            estado = status.get(
                (recorrente["id"], ano_mes),
                {"ativo": bool(recorrente["ativo_padrao"]), "pago": False},
            )
            dia = min(
                int(recorrente["dia_cobranca"] or 1),
                calendar.monthrange(ano, mes)[1],
            )
            vencimento = date(ano, mes, dia)
            if estado["ativo"] and not estado["pago"] and vencimento <= data_limite:
                pendente = dict(recorrente)
                pendente["ano_mes"] = ano_mes
                pendente["data_vencimento"] = vencimento.isoformat()
                pendentes.append(pendente)
            if mes == 12:
                ano, mes = ano + 1, 1
            else:
                mes += 1
    pendentes.sort(key=lambda item: (item["data_vencimento"], item["descricao"].lower()))
    return pendentes

def toggle_recorrente_mes(recorrente_id, ano_mes, ativo):
    """Ativa ou pausa a cobrança de um gasto recorrente em um mês específico."""
    try:
        ano, mes = (int(parte) for parte in ano_mes.split("-"))
        if date(ano, mes, 1).strftime("%Y-%m") != ano_mes:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Selecione um mês válido.") from None
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE;")
        cursor.execute("""
            SELECT pago FROM recorrentes_status_mes
            WHERE recorrente_id = ? AND ano_mes = ?;
        """, (recorrente_id, ano_mes))
        estado = cursor.fetchone()
        if estado and estado["pago"] and not ativo:
            raise ValueError("Desfaça o pagamento antes de pausar este mês.")
        cursor.execute("""
            INSERT INTO recorrentes_status_mes (recorrente_id, ano_mes, ativo)
            VALUES (?, ?, ?)
            ON CONFLICT(recorrente_id, ano_mes) DO UPDATE SET ativo = excluded.ativo;
        """, (recorrente_id, ano_mes, 1 if ativo else 0))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def add_cartao(nome, limite_total, fechamento_dia, vencimento_dia, cor="#3b82f6", bandeira="Mastercard", limite_ilimitado=False, validade=None):
    """Cadastra novo cartão de crédito."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO cartoes (nome, limite_total, fechamento_dia, vencimento_dia, cor, bandeira, limite_ilimitado, validade, ativo)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1);
    """, (nome, limite_total, fechamento_dia, vencimento_dia, cor, bandeira, int(limite_ilimitado), validade or None))
    conn.commit()
    conn.close()

def update_cartao(cartao_id, nome, limite_total, fechamento_dia, vencimento_dia, cor, bandeira, limite_ilimitado=False, validade=None):
    """Atualiza dados do cartão e recalcula faturas pendentes."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE cartoes
        SET nome = ?, limite_total = ?, fechamento_dia = ?, vencimento_dia = ?, cor = ?, bandeira = ?, limite_ilimitado = ?, validade = ?
        WHERE id = ?;
    """, (nome, limite_total, fechamento_dia, vencimento_dia, cor, bandeira, int(limite_ilimitado), validade or None, cartao_id))

    # Recalcular datas dos lançamentos e parcelas ligados a este cartão
    cursor.execute("SELECT id, data FROM lancamentos WHERE cartao_id = ?;", (cartao_id,))
    for l in cursor.fetchall():
        fat_mes, mes_venc, dt_venc = calcular_fatura_e_vencimento(l["data"], fechamento_dia, vencimento_dia)
        cursor.execute("""
            UPDATE lancamentos
            SET fatura_mes = ?, mes_vencimento = ?, data_vencimento = ?
            WHERE id = ?;
        """, (fat_mes, mes_venc, dt_venc, l["id"]))

    conn.commit()
    conn.close()

def delete_cartao(cartao_id):
    """Remove um cartão de crédito."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM cartoes WHERE id = ?;", (cartao_id,))
    conn.commit()
    conn.close()

def exportar_backup_json():
    """Gera um dump JSON completo estruturado conforme requisito da planilha."""
    conn = get_db_connection()
    cursor = conn.cursor()

    config = get_configuracoes()
    limites = get_limites_categoria()
    cartoes = [dict(r) for r in cursor.execute("SELECT * FROM cartoes;").fetchall()]
    lancamentos = [dict(r) for r in cursor.execute("SELECT * FROM lancamentos;").fetchall()]
    parceladas = [dict(r) for r in cursor.execute("SELECT * FROM compras_parceladas;").fetchall()]
    parcelas_detalhe = [dict(r) for r in cursor.execute("SELECT * FROM parcelas_detalhe;").fetchall()]
    recorrentes = [dict(r) for r in cursor.execute("SELECT * FROM gastos_recorrentes;").fetchall()]
    status_recorrentes = [dict(r) for r in cursor.execute("SELECT * FROM recorrentes_status_mes;").fetchall()]
    rendas_anuais = [
        dict(r) for r in cursor.execute("SELECT * FROM rendas_anuais ORDER BY ano;").fetchall()
    ]
    rendas_mensais = [
        dict(r) for r in cursor.execute("SELECT * FROM rendas_mensais ORDER BY ano_mes;").fetchall()
    ]

    conn.close()

    limites_dict = {item["categoria"]: item["limite_mensal"] for item in limites}

    return {
        "configuracoes": {
            "salario": config["salario"],
            "outras_rendas": config["outras_rendas"],
            "limites_categoria": limites_dict,
            "ano_ativo": config["ano_ativo"],
            "formato_data": config["formato_data"],
            "renda_variavel_mensal": config["renda_variavel_mensal"],
            "rendas_anuais": rendas_anuais,
            "rendas_mensais": rendas_mensais,
        },
        "saldos": {
            "conta_corrente": config["saldo_conta_corrente"],
            "investimentos": config["valor_investido"],
            "patrimonio_total": config["patrimonio_total"]
        },
        "cartoes": cartoes,
        "lancamentos": lancamentos,
        "compras_parceladas": parceladas,
        "parcelas_detalhe": parcelas_detalhe,
        "gastos_recorrentes": recorrentes,
        "recorrentes_status_mes": status_recorrentes,
        "versao": "2.0",
        "data_exportacao": datetime.now().isoformat()
    }

# ----------------- MOTOR DE CLASSIFICAÇÃO AUTOMÁTICA DE DESPESAS -----------------

REGRAS_CATEGORIZACAO = {
    "Alimentação": [
        "ifood", "rappi", "mercado", "supermercado", "pão de açúcar", "carrefour", "extra", 
        "assai", "atacadão", "bar", "restaurante", "almoço", "jantar", "lanche", "padaria", 
        "açougue", "hortifruti", "mcdonald", "burger", "pizzaria", "café", "cafeteria", 
        "choperia", "churrascaria", "subway", "bobs", "comida", "refeição", "sorveteria"
    ],
    "Transporte": [
        "uber", "99", "99pop", "taxi", "combustível", "gasolina", "etanol", "posto", "ipiranga", 
        "shell", "br", "petrobras", "estacionamento", "sem parar", "pedagio", "pedágio", "veloe", 
        "bilhete", "metrô", "ônibus", "oficina", "mecânico", "pneu", "troca de óleo", "estapar"
    ],
    "Moradia": [
        "aluguel", "condomínio", "enel", "cpfl", "cemig", "luz", "energia", "sabesp", "sanepar", 
        "água", "gás", "internet", "claro", "vivo", "tim", "oi", "iptu", "reforma", "eletricista", 
        "encanador", "marcenaria", "limpeza", "diarista", "faxina", "copel", "comgás"
    ],
    "Saúde": [
        "farmácia", "drogaria", "droga raia", "drogasil", "pacheco", "são paulo", "remédio", 
        "medicamento", "consulta", "médico", "dentista", "odontologia", "psicólogo", "terapia", 
        "exame", "laboratório", "fleury", "unimed", "plano de saúde", "hospital", "ótica"
    ],
    "Lazer": [
        "netflix", "spotify", "amazon prime", "disney", "hbo", "max", "cinema", "ingresso", 
        "show", "teatro", "jogo", "steam", "playstation", "xbox", "nintendo", "balada", "festa", 
        "streaming", "parque", "clube", "passeio", "barzinho"
    ],
    "Educação": [
        "curso", "faculdade", "universidade", "mensalidade", "colégio", "escola", "livro", 
        "livraria", "udemy", "alura", "pós", "material escolar", "apostila", "idioma", "inglês", "cultura inglesa"
    ],
    "Vestuário": [
        "zara", "renner", "riachuelo", "c&a", "roupas", "camisa", "calça", "sapato", "calçados", 
        "tênis", "centauro", "nike", "adidas", "shein", "moda", "vestuário", "bolsa", "arezzo"
    ],
    "Tecnologia": [
        "kabum", "dell", "informática", "amazon", "apple", "celular", "smartphone", "notebook", 
        "computador", "fone", "teclado", "mouse", "processador", "hardware", "eletrônicos", "pichau", "terabyte"
    ],
    "Pessoal": [
        "perfume", "salão", "cabelo", "estética", "manicure", "depilação", "barbearia", 
        "cosméticos", "maquiagem", "boticário", "natura", "sephora"
    ],
    "Viagens": [
        "decolar", "latam", "gol", "azul", "booking", "airbnb", "hotel", "pousada", 
        "passagem", "aeroporto", "milhas", "trip", "cvc", "hostel"
    ]
}

def classificar_despesa(descricao):
    """
    Classifica automaticamente uma despesa com base em:
    1. Memória do histórico do usuário no banco SQLite.
    2. Dicionário contextual de padrões e palavras-chave.
    """
    if not descricao:
        return {"categoria": None, "origem": "nenhuma"}

    desc_lower = descricao.strip().lower()

    # 1. Checar memória do usuário no banco SQLite
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT categoria, COUNT(*) as qtd
            FROM lancamentos
            WHERE LOWER(descricao) = ?
            GROUP BY categoria
            ORDER BY qtd DESC
            LIMIT 1;
        """, (desc_lower,))
        row = cursor.fetchone()
        if row:
            conn.close()
            return {"categoria": row["categoria"], "origem": "historico_usuario"}

        # Busca aproximada por palavras-chave com mais de 3 caracteres
        palavras = [p for p in desc_lower.split() if len(p) >= 4]
        for p in palavras:
            cursor.execute("""
                SELECT categoria, COUNT(*) as qtd
                FROM lancamentos
                WHERE LOWER(descricao) LIKE ?
                GROUP BY categoria
                ORDER BY qtd DESC
                LIMIT 1;
            """, (f"%{p}%",))
            row = cursor.fetchone()
            if row:
                conn.close()
                return {"categoria": row["categoria"], "origem": "historico_aproximado"}
        conn.close()
    except Exception:
        pass

    # 2. Checar dicionário contextual
    for cat, palavras_chave in REGRAS_CATEGORIZACAO.items():
        for palavra in palavras_chave:
            if palavra in desc_lower:
                return {"categoria": cat, "origem": "regras_inteligentes", "palavra_chave": palavra}

    return {"categoria": "Outros", "origem": "padrao"}
