import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import webbrowser
import pandas as pd
from cache_manager import CacheManager
from normalizador import limpiar_nit
from motor_similitud import (
    BuscadorSimilitudSecop,
    ALCANCE_AMBOS,
    ALCANCE_INDIVIDUAL,
    ALCANCE_CONSORCIOS,
)
from secop_client import (
    SecopClient,
    MODO_VIGENTES_CUMPLIDOS,
    MODO_SOLO_VIGENTES,
    MODO_SOLO_CUMPLIDOS,
    MODO_TODOS,
)


def formatear_moneda(valor: float) -> str:
    texto = f"{valor:,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"${texto}"


class VentanaEmergenteEstado(tk.Toplevel):
    """Panel flotante para seleccionar el filtro de estado."""

    def __init__(self, master, widget_ancla: tk.Widget, opciones: list[tuple], modo_actual: str, al_seleccionar):
        super().__init__(master)
        self.al_seleccionar = al_seleccionar
        self.overrideredirect(True)
        self.configure(bg="#CBD5E1", padx=1, pady=1)

        contenedor = tk.Frame(self, bg="#FFFFFF", padx=8, pady=8)
        contenedor.pack(fill="both", expand=True)

        tk.Label(
            contenedor,
            text="Filtrar contratos por estado",
            bg="#FFFFFF",
            fg="#64748B",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill="x", padx=6, pady=(2, 6))

        tk.Frame(contenedor, bg="#E2E8F0", height=1).pack(fill="x", padx=4, pady=(0, 6))

        for codigo, titulo, descripcion, color in opciones:
            es_activo = codigo == modo_actual
            bg_item = "#EFF6FF" if es_activo else "#FFFFFF"

            fila = tk.Frame(contenedor, bg=bg_item, cursor="hand2", padx=8, pady=6)
            fila.pack(fill="x", pady=2)

            marca = "✓ " if es_activo else "    "
            lbl_tit = tk.Label(
                fila,
                text=f"{marca}{titulo}",
                bg=bg_item,
                fg=color if es_activo else "#0F172A",
                font=("Segoe UI", 9, "bold" if es_activo else "normal"),
                anchor="w",
            )
            lbl_tit.pack(fill="x")

            lbl_desc = tk.Label(
                fila,
                text=f"      {descripcion}",
                bg=bg_item,
                fg="#64748B",
                font=("Segoe UI", 8),
                anchor="w",
            )
            lbl_desc.pack(fill="x")

            for w in (fila, lbl_tit, lbl_desc):
                w.bind("<Button-1>", lambda _e, c=codigo: self._elegir(c))
                w.bind("<Enter>", lambda _e, f=fila, lt=lbl_tit, ld=lbl_desc: self._hover(f, lt, ld, "#F1F5F9"))
                w.bind(
                    "<Leave>",
                    lambda _e, f=fila, lt=lbl_tit, ld=lbl_desc, base=bg_item: self._hover(f, lt, ld, base),
                )

        self.update_idletasks()
        x = widget_ancla.winfo_rootx()
        y = widget_ancla.winfo_rooty() + widget_ancla.winfo_height() + 4
        self.geometry(f"+{x}+{y}")

        self.focus_force()
        self.bind("<FocusOut>", self._al_perder_foco)
        self.bind("<Escape>", lambda _e: self.destroy())

    @staticmethod
    def _hover(fila, lbl_tit, lbl_desc, color_bg):
        fila.configure(bg=color_bg)
        lbl_tit.configure(bg=color_bg)
        lbl_desc.configure(bg=color_bg)

    def _al_perder_foco(self, _event):
        if self.winfo_exists():
            self.after(80, self._verificar_cierre)

    def _verificar_cierre(self):
        if self.winfo_exists() and self.focus_displayof() is None:
            self.destroy()

    def _elegir(self, codigo: str):
        self.destroy()
        self.al_seleccionar(codigo)


class AplicacionSecopGUI(tk.Tk):
    OPCIONES_ESTADO = [
        (
            MODO_VIGENTES_CUMPLIDOS,
            "Vigentes y Cumplidos",
            "Adjudicado, Celebrado, Modificado, Liquidado y Terminado",
            "#1D63DC",
        ),
        (
            MODO_SOLO_VIGENTES,
            "Solo Vigentes / Adjudicados",
            "Adjudicado, Celebrado, En ejecución y Modificado",
            "#0E7490",
        ),
        (
            MODO_SOLO_CUMPLIDOS,
            "Solo Cumplidos / Finalizados",
            "Liquidado, Terminado y Cerrado",
            "#15803D",
        ),
        (
            MODO_TODOS,
            "Todos los estados",
            "Incluye procesos convocados, borradores o descartados",
            "#475569",
        ),
    ]

    ALCANCES = {
        "Individual y Consorcios": ALCANCE_AMBOS,
        "Solo Individual (NIT)": ALCANCE_INDIVIDUAL,
        "Solo Consorcios / UT": ALCANCE_CONSORCIOS,
    }

    def __init__(self):
        super().__init__()
        self.title("Buscador de Contratos y Consorcios por NIT - SECOP I / SECOP II")
        self.geometry("1400x730")
        self.minsize(1100, 600)
        self.configure(bg="#F2F4F8")

        self.resultados = {
            "secop_1": pd.DataFrame(),
            "secop_2": pd.DataFrame(),
            "total_consorcios": 0,
        }
        self.modo_estado_actual = MODO_VIGENTES_CUMPLIDOS
        self.vista_actual = "secop_1"
        self.popup_estado = None
        self.busqueda_en_curso = False
        self.cache_manager = CacheManager()

        self.var_nit = tk.StringVar()
        self.var_alcance = tk.StringVar(value="Individual y Consorcios")

        self._configurar_estilos()
        self._construir_menu()
        self._construir_ui()

    def _configurar_estilos(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(
            "Secop.Treeview",
            background="#FFFFFF",
            foreground="#1E293B",
            fieldbackground="#FFFFFF",
            rowheight=28,
            font=("Segoe UI", 9),
            bordercolor="#D1D5DB",
            borderwidth=1,
        )
        style.configure(
            "Secop.Treeview.Heading",
            background="#1B263B",
            foreground="#FFFFFF",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padding=(8, 7),
        )
        style.map("Secop.Treeview.Heading", background=[("active", "#273854")])
        style.map(
            "Secop.Treeview",
            background=[("selected", "#DBEAFE")],
            foreground=[("selected", "#1E3A8A")],
        )

    def _construir_menu(self):
        menubar = tk.Menu(self)
        menu_archivo = tk.Menu(menubar, tearoff=0)
        menu_archivo.add_command(label="Exportar a Excel...", command=self.exportar_excel)
        menu_archivo.add_command(label="Limpiar caché local (forzar descarga)", command=self.limpiar_cache_local)
        menu_archivo.add_separator()
        menu_archivo.add_command(label="Salir", command=self.destroy)
        menubar.add_cascade(label="Archivo", menu=menu_archivo)
        self.config(menu=menubar)

    def _construir_ui(self):
        lbl_seccion_top = tk.Label(
            self,
            text="Parámetros de Búsqueda",
            bg="#F2F4F8",
            fg="#111827",
            font=("Segoe UI", 10, "bold"),
        )
        lbl_seccion_top.pack(anchor="w", padx=16, pady=(10, 4))

        panel_top = tk.Frame(
            self,
            bg="#FFFFFF",
            highlightbackground="#D1D5DB",
            highlightthickness=1,
            padx=14,
            pady=12,
        )
        panel_top.pack(fill="x", padx=16, pady=(0, 10))

        tk.Label(panel_top, text="NIT:", bg="#FFFFFF", fg="#1F2937", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self.entry_nit = ttk.Combobox(
            panel_top,
            textvariable=self.var_nit,
            values=self.cache_manager.obtener_nits_historial(),
            width=20,
            font=("Segoe UI", 10),
        )
        self.entry_nit.pack(side="left", padx=(0, 14), ipady=2)
        self.entry_nit.focus_set()
        self.entry_nit.bind("<Return>", lambda _e: self.iniciar_busqueda())

        tk.Label(panel_top, text="Alcance:", bg="#FFFFFF", fg="#1F2937", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self.combo_alcance = ttk.Combobox(
            panel_top,
            textvariable=self.var_alcance,
            values=list(self.ALCANCES.keys()),
            state="readonly",
            width=22,
            font=("Segoe UI", 9),
        )
        self.combo_alcance.pack(side="left", padx=(0, 14), ipady=3)

        self.btn_estado = tk.Button(
            panel_top,
            text="Cambiar Filtro Estado ▾",
            bg="#0E7490",
            fg="#FFFFFF",
            activebackground="#0C6178",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self.abrir_ventana_estado,
        )
        self.btn_estado.pack(side="left", padx=(0, 10))

        self.btn_buscar = tk.Button(
            panel_top,
            text="Buscar en SECOP",
            bg="#1D63DC",
            fg="#FFFFFF",
            activebackground="#174FB3",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=5,
            cursor="hand2",
            command=self.iniciar_busqueda,
        )
        self.btn_buscar.pack(side="left", padx=(0, 14))

        self.lbl_filtro_activo = tk.Label(
            panel_top,
            text="Estado: Vigentes y Cumplidos",
            bg="#FFFFFF",
            fg="#1D63DC",
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_filtro_activo.pack(side="left", padx=(0, 12))

        self.lbl_nit_info = tk.Label(
            panel_top,
            text="",
            bg="#FFFFFF",
            fg="#4B5563",
            font=("Segoe UI", 9),
        )
        self.lbl_nit_info.pack(side="left")

        # --- TÍTULO CENTRAL DE TABLA ---
        self.lbl_titulo_tabla = tk.Label(
            self,
            text="Resultados SECOP I (Procesos directos y por consorcio)",
            bg="#F2F4F8",
            fg="#111827",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_titulo_tabla.pack(pady=(2, 6))

        # --- TABLA DE RESULTADOS ---
        frame_tabla = tk.Frame(
            self,
            bg="#FFFFFF",
            highlightbackground="#D1D5DB",
            highlightthickness=1,
        )
        frame_tabla.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        self.tree = ttk.Treeview(frame_tabla, style="Secop.Treeview", show="headings")
        scroll_y = ttk.Scrollbar(frame_tabla, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(frame_tabla, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<Double-1>", self._ver_detalle_fila)
        self.tree.bind("<ButtonRelease-1>", self._al_hacer_clic_tabla)
        self.tree.bind("<Motion>", self._al_mover_mouse_tabla)
        self._configurar_columnas_secop1()

        # --- BARRA INFERIOR ---
        barra_inferior = tk.Frame(self, bg="#F2F4F8")
        barra_inferior.pack(fill="x", padx=16, pady=(2, 14))

        self.lbl_status = tk.Label(
            barra_inferior,
            text="Listo. Ingresa el NIT y pulsa 'Buscar en SECOP'.",
            bg="#F2F4F8",
            fg="#374151",
            font=("Segoe UI", 9),
        )
        self.lbl_status.pack(side="left")

        btn_excel = tk.Button(
            barra_inferior,
            text="Exportar a Excel",
            bg="#16A34A",
            fg="#FFFFFF",
            activebackground="#15803D",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self.exportar_excel,
        )
        btn_excel.pack(side="right", padx=(8, 0))

        btn_limpiar = tk.Button(
            barra_inferior,
            text="Limpiar Resultados",
            bg="#DC2626",
            fg="#FFFFFF",
            activebackground="#B91C1C",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self.limpiar_tabla,
        )
        btn_limpiar.pack(side="right", padx=(8, 0))

        self.btn_cambiar_vista = tk.Button(
            barra_inferior,
            text="Ver SECOP II (Procesos y Consorcios)",
            bg="#1D63DC",
            fg="#FFFFFF",
            activebackground="#174FB3",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self.alternar_vista_tabla,
        )
        self.btn_cambiar_vista.pack(side="right")

        btn_abrir_pagina = tk.Button(
            barra_inferior,
            text="Abrir Página SECOP",
            bg="#0F766E",
            fg="#FFFFFF",
            activebackground="#115E59",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self.abrir_pagina_seleccionada,
        )
        btn_abrir_pagina.pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _e: self.iniciar_busqueda())

    def abrir_ventana_estado(self):
        if self.popup_estado is not None and self.popup_estado.winfo_exists():
            self.popup_estado.destroy()
            return
        self.popup_estado = VentanaEmergenteEstado(
            master=self,
            widget_ancla=self.btn_estado,
            opciones=self.OPCIONES_ESTADO,
            modo_actual=self.modo_estado_actual,
            al_seleccionar=self._aplicar_nuevo_estado,
        )

    def _aplicar_nuevo_estado(self, nuevo_modo: str):
        self.modo_estado_actual = nuevo_modo
        for codigo, titulo, _desc, color in self.OPCIONES_ESTADO:
            if codigo == nuevo_modo:
                self.lbl_filtro_activo.config(text=f"Estado: {titulo}", fg=color)
                break
        if self.entry_nit.get().strip():
            self.iniciar_busqueda()

    def _configurar_columnas_secop1(self):
        columnas = [
            ("vinculo", "VÍNCULO", 140, "center"),
            ("estado", "ESTADO DEL CONTRATO", 125, "center"),
            ("proceso", "NÚMERO DEL PROCESO", 135, "center"),
            ("nit", "NIT CONTRATO", 120, "center"),
            ("contratista", "CONTRATISTA / CONSORCIO", 250, "w"),
            ("entidad", "ENTIDAD CONTRATANTE", 250, "w"),
            ("departamento", "DEPARTAMENTO", 125, "center"),
            ("valor", "PRECIO / VALOR", 130, "e"),
            ("enlace", "PÁGINA SECOP", 115, "center"),
        ]
        self.tree["columns"] = [c[0] for c in columnas]
        for col_id, titulo, ancho, alineacion in columnas:
            self.tree.heading(col_id, text=titulo)
            self.tree.column(col_id, width=ancho, anchor=alineacion)

        self.tree.tag_configure("directo", background="#FFFFFF")
        self.tree.tag_configure("consorcio", background="#EFF6FF")

    def _configurar_columnas_secop2(self):
        columnas = [
            ("vinculo", "VÍNCULO", 145, "center"),
            ("id_proceso", "ID DEL PROCESO", 160, "center"),
            ("estado", "ESTADO", 125, "center"),
            ("nit", "NIT", 135, "center"),
            ("nombre", "CONTRATISTA / CONSORCIO", 240, "w"),
            ("grupo", "ES CONSORCIO / UT", 115, "center"),
            ("rep_legal", "REPRESENTANTE LEGAL", 170, "w"),
            ("entidad", "ENTIDAD CONTRATANTE", 200, "w"),
            ("enlace", "PÁGINA SECOP", 115, "center"),
        ]
        self.tree["columns"] = [c[0] for c in columnas]
        for col_id, titulo, ancho, alineacion in columnas:
            self.tree.heading(col_id, text=titulo)
            self.tree.column(col_id, width=ancho, anchor=alineacion)

        self.tree.tag_configure("directo", background="#FFFFFF")
        self.tree.tag_configure("consorcio", background="#EFF6FF")

    def iniciar_busqueda(self):
        if self.busqueda_en_curso:
            return
        nit = self.entry_nit.get().strip()
        if not nit:
            messagebox.showwarning("NIT requerido", "Ingresa un número de NIT para realizar la búsqueda.")
            return

        info = limpiar_nit(nit)
        if not info["base"]:
            messagebox.showwarning("NIT inválido", "El valor ingresado no contiene dígitos válidos.")
            return

        self.cache_manager.guardar_nit_historial(nit)
        self.entry_nit["values"] = self.cache_manager.obtener_nits_historial()

        self.lbl_nit_info.config(text=f"NIT Base: {info['base']} | DV DIAN: {info['dv_calculado']}")
        alcance = self.ALCANCES.get(self.var_alcance.get(), ALCANCE_AMBOS)

        self.busqueda_en_curso = True
        self.btn_buscar.config(state="disabled", text="Buscando...")
        self.lbl_status.config(text="Consultando procesos directos y contratos de consorcios vinculados...")

        hilo = threading.Thread(
            target=self._ejecutar_consulta_background,
            args=(nit, self.modo_estado_actual, alcance),
            daemon=True,
        )
        hilo.start()

    def _ejecutar_consulta_background(self, nit: str, modo_estado: str, alcance: str):
        try:
            buscador = BuscadorSimilitudSecop()
            res = buscador.ejecutar_busqueda(
                nit_objetivo=nit,
                modo_estado=modo_estado,
                alcance_busqueda=alcance,
            )
            self.after(0, lambda: self._mostrar_resultados(res))
        except Exception as exc:
            self.after(0, lambda: self._mostrar_error(str(exc)))

    def _mostrar_resultados(self, res: dict):
        self.busqueda_en_curso = False
        self.resultados = res
        self.btn_buscar.config(state="normal", text="Buscar en SECOP")
        self.vista_actual = "secop_1"
        self.btn_cambiar_vista.config(text="Ver SECOP II (Procesos y Consorcios)")
        self._renderizar_tabla_actual()

        n_s1 = len(res["secop_1"])
        n_s2 = len(res["secop_2"])
        n_cons = res.get("total_consorcios", 0)
        aviso_trunc = " | Aviso: límite de paginación alcanzado." if res.get("truncado") else ""
        self.lbl_status.config(
            text=f"Finalizado: {n_s1} procesos en SECOP I y {n_s2} procesos/contratos en SECOP II ({n_cons} consorcios vinculados).{aviso_trunc}"
        )

    def _mostrar_error(self, mensaje: str):
        self.busqueda_en_curso = False
        self.btn_buscar.config(state="normal", text="Buscar en SECOP")
        self.lbl_status.config(text="Error al consultar SECOP.")
        messagebox.showerror("Error en la consulta", f"No se pudo completar la consulta:\n{mensaje}")

    def _renderizar_tabla_actual(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        if self.vista_actual == "secop_1":
            self.lbl_titulo_tabla.config(text="Resultados SECOP I (Procesos directos y por consorcio)")
            self._configurar_columnas_secop1()
            df = self.resultados["secop_1"]

            for idx, row in df.iterrows():
                tag = "consorcio" if "Consorcio" in str(row["Vinculo"]) else "directo"
                texto_enlace = "Abrir SECOP ↗" if row.get("URL_Fuente") else "No disponible"
                self.tree.insert(
                    "",
                    "end",
                    iid=str(idx),
                    values=(
                        row["Vinculo"],
                        row["Estado_Contrato"],
                        row["Numero_Proceso"],
                        row["NIT_Registrado"],
                        row["Contratista_o_Consorcio"],
                        row["Entidad_Contratante"],
                        row["Departamento"],
                        formatear_moneda(row["Valor_Contrato"]),
                        texto_enlace,
                    ),
                    tags=(tag,),
                )
        else:
            self.lbl_titulo_tabla.config(text="Resultados SECOP II (ID del Proceso y Consorcios)")
            self._configurar_columnas_secop2()
            df = self.resultados["secop_2"]

            for idx, row in df.iterrows():
                tag = "consorcio" if "Consorcio" in str(row["Vinculo"]) else "directo"
                texto_enlace = "Abrir SECOP ↗" if row.get("URL_Fuente") else "No disponible"
                self.tree.insert(
                    "",
                    "end",
                    iid=str(idx),
                    values=(
                        row["Vinculo"],
                        row["ID_Proceso"],
                        row["Estado_Contrato"],
                        row["NIT"],
                        row["Nombre_Proveedor"],
                        row["Es_Consorcio_Grupo"],
                        row["Representante_Legal"],
                        row["Entidad_Contratante"],
                        texto_enlace,
                    ),
                    tags=(tag,),
                )

    def alternar_vista_tabla(self):
        if self.vista_actual == "secop_1":
            self.vista_actual = "secop_2"
            self.btn_cambiar_vista.config(text="Ver SECOP I (Procesos)")
        else:
            self.vista_actual = "secop_1"
            self.btn_cambiar_vista.config(text="Ver SECOP II (Procesos y Consorcios)")
        self._renderizar_tabla_actual()

    def limpiar_tabla(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.resultados = {
            "secop_1": pd.DataFrame(),
            "secop_2": pd.DataFrame(),
            "total_consorcios": 0,
        }
        self.lbl_status.config(text="Resultados limpiados.")

    def limpiar_cache_local(self):
        cliente = SecopClient()
        cliente.limpiar_cache()
        messagebox.showinfo("Caché limpiada", "Se eliminaron las consultas guardadas localmente.")

    def _obtener_url_fila(self, idx: int) -> str:
        df = self.resultados.get(self.vista_actual, pd.DataFrame())
        if df.empty or idx not in df.index:
            return ""
        return str(df.loc[idx].get("URL_Fuente") or "").strip()

    def _abrir_url_indice(self, idx: int):
        url = self._obtener_url_fila(idx)
        if not url:
            messagebox.showinfo("Enlace no disponible", "Este registro no tiene una URL de SECOP reportada por la API.")
            return
        webbrowser.open_new_tab(url)

    def abrir_pagina_seleccionada(self):
        seleccion = self.tree.selection()
        if not seleccion:
            messagebox.showinfo("Sin selección", "Selecciona una fila de la tabla para abrir su página en SECOP.")
            return
        self._abrir_url_indice(int(seleccion[0]))

    def _al_hacer_clic_tabla(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region != "cell":
            return
        col_ref = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if not row_id or not col_ref.startswith("#"):
            return
        col_idx = int(col_ref[1:]) - 1
        cols = self.tree["columns"]
        if 0 <= col_idx < len(cols) and cols[col_idx] == "enlace":
            self._abrir_url_indice(int(row_id))

    def _al_mover_mouse_tabla(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region == "cell":
            col_ref = self.tree.identify_column(event.x)
            row_id = self.tree.identify_row(event.y)
            cols = self.tree["columns"]
            if row_id and col_ref.startswith("#"):
                col_idx = int(col_ref[1:]) - 1
                if 0 <= col_idx < len(cols) and cols[col_idx] == "enlace" and self._obtener_url_fila(int(row_id)):
                    self.tree.configure(cursor="hand2")
                    return
        self.tree.configure(cursor="")

    def _ver_detalle_fila(self, _event):
        seleccion = self.tree.selection()
        if not seleccion:
            return
        idx = int(seleccion[0])

        if self.vista_actual == "secop_1":
            fila = self.resultados["secop_1"].loc[idx]
            titulo = "Detalle del Proceso (SECOP I)"
            detalle = (
                f"Vínculo: {fila['Vinculo']}\n"
                f"Estado del Contrato: {fila['Estado_Contrato']}\n"
                f"Número del Proceso: {fila['Numero_Proceso']}\n"
                f"NIT Contrato: {fila['NIT_Registrado']}\n"
                f"Contratista / Consorcio: {fila['Contratista_o_Consorcio']}\n"
                f"Entidad Contratante: {fila['Entidad_Contratante']}\n"
                f"Departamento: {fila['Departamento']}\n"
                f"Precio / Valor: {formatear_moneda(fila['Valor_Contrato'])}"
            )
        else:
            fila = self.resultados["secop_2"].loc[idx]
            titulo = "Detalle del Proceso (SECOP II)"
            detalle = (
                f"Vínculo: {fila['Vinculo']}\n"
                f"ID del Proceso: {fila['ID_Proceso']}\n"
                f"Estado: {fila['Estado_Contrato']}\n"
                f"NIT: {fila['NIT']}\n"
                f"Contratista / Consorcio: {fila['Nombre_Proveedor']}\n"
                f"Es Consorcio / UT: {fila['Es_Consorcio_Grupo']}\n"
                f"Representante Legal: {fila['Representante_Legal']}\n"
                f"Entidad: {fila['Entidad_Contratante']}"
            )

        url = str(fila.get("URL_Fuente") or "").strip()
        if url:
            if messagebox.askyesno(titulo, f"{detalle}\n\nURL: {url}\n\n¿Deseas abrir esta página en el navegador?"):
                webbrowser.open_new_tab(url)
        else:
            messagebox.showinfo(titulo, detalle)

    def exportar_excel(self):
        if self.resultados["secop_1"].empty and self.resultados["secop_2"].empty:
            messagebox.showinfo("Sin datos", "Realiza primero una búsqueda antes de exportar.")
            return
        ruta = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Archivo Excel", "*.xlsx")],
            initialfile="resultados_secop.xlsx",
        )
        if ruta:
            BuscadorSimilitudSecop.exportar_excel(self.resultados, ruta)
            messagebox.showinfo("Exportación exitosa", f"Reporte guardado en:\n{ruta}")