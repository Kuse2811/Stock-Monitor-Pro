script:
  stock_refresh_license:
    alias: Lizenz & Abo prüfen
    sequence:
      - event: stock_monitor_refresh_license
  stock_test_ntfy:
    alias: ntfy.sh Test-Push senden
    sequence:
      - event: stock_monitor_test_ntfy
  stock_ask_gemini:
    alias: Frage an Gemini absenden
    sequence:
      - event: stock_monitor_ask_gemini
        event_data:
          question: "{{ states('input_text.stock_gemini_prompt') }}"
  stock_clear_gemini_qa:
    alias: KI-Antwort ausblenden
    sequence:
      - event: stock_monitor_clear_qa
  stock_briefing_close:
    alias: Briefing schließen
    sequence:
      - action: input_boolean.turn_off
        target:
          entity_id: input_boolean.stock_show_briefing
      - event: stock_monitor_ui_action
        event_data:
          action: briefing-CLOSE
  stock_scanner_core_toggle:
    alias: Core-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_core_rank
      - event: stock_monitor_ui_action
        event_data:
          action: scanner-core-TOGGLE
  stock_scanner_swing_toggle:
    alias: Swing-Rangliste ein-/ausblenden
    sequence:
      - action: input_boolean.toggle
        target:
          entity_id: input_boolean.stock_show_scanner_swing_rank
      - event: stock_monitor_ui_action
        event_data:
          action: scanner-swing-TOGGLE
  stock_watchlist_add:
    alias: Position speichern
    sequence:
      - event: stock_monitor_add
        event_data:
          ticker: "{{ states('input_text.stock_ticker_input') }}"
          name: "{{ states('input_text.stock_name_input') }}"
          buy_in: "{{ states('input_number.stock_buy_in_input') | float(0) }}"
          shares: "{{ states('input_number.stock_shares_input') | float(0) }}"
          strategy: "{{ states('input_select.stock_strategy_input') }}"
  stock_watchlist_info:
    alias: Detailansicht für Ticker öffnen
    sequence:
      - event: stock_monitor_info
        event_data:
          ticker: "{{ ticker | default(states('input_text.stock_ticker_input')) }}"
  stock_opportunity_scan:
    alias: Scanner jetzt starten
    sequence:
      - event: stock_monitor_scan
  stock_send_briefing_now:
    alias: Morgen-Briefing jetzt erstellen
    sequence:
      - event: stock_monitor_briefing
