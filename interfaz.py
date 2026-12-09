import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import pandas as pd
from normalizador import limpiar_nit
from motor_similitud import BuscadorSimilitudSecop


def formatear_moneda(valor: float) -> str:
    """Formatea valores numéricos estilo colombiano: $4.433.045.551,00"""
    texto = f"{valor:,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"${texto}"


class AplicacionSecopGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Buscador Profesional de Licitaciones y Consorcios - SECOP")
        self.geometry("1340x740")
        self.minsize(1100, 620)
        self.configure(bg="#F2F4F8")

        self.resultados = {"contratos": pd.DataFrame(), "proveedores_s2": pd.DataFrame()}
        self.solo_adj_cel = tk.BooleanVar(value=True)
        self.vista_actual = "contratos"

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
            padding=(6, 7),
        )
        style.map(
            "Secop.Treeview.Heading",
            background=[("active", "#273854")],
        )
        style.map(
            "Secop.Treeview",
            background=[("selected", "#DBEAFE")],
            foreground=[("selected", "#1E3A8A")],
        )

    def _construir_menu(self):
        menubar = tk.Menu(self)
        menu_archivo = tk.Menu(menubar, tearoff=0)
        menu_archivo.add_command(label="Exportar a Excel...", command=self.exportar_excel)
        menu_archivo.add_separator()
        menu_archivo.add_command(label="Salir", command=self.destroy)
        menubar.add_cascade(label="Archivo", menu=menu_archivo)
        self.config(menu=menubar)

    def _construir_ui(self):
        # --- SECCIÓN SUPERIOR: PARÁMETROS DE BÚSQUEDA ---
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

        # Campo NIT
        tk.Label(panel_top, text="NIT:", bg="#FFFFFF", fg="#1F2937", font=("Segoe UI", 9)).pack(
            side="left", padx=(0, 6)
        )
        self.entry_nit = tk.Entry(
            panel_top, width=16, font=("Segoe UI", 9), relief="solid", bd=1
        )
        self.entry_nit.pack(side="left", padx=(0, 14), ipady=4)

        # Campo Razón Social / Consorcio
        tk.Label(
            panel_top, text="Razón Social / Consorcio:", bg="#FFFFFF", fg="#1F2937", font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 6))
        self.entry_nombre = tk.Entry(
            panel_top, width=32, font=("Segoe UI", 9), relief="solid", bd=1
        )
        self.entry_nombre.pack(side="left", padx=(0, 14), ipady=4)

        # Campo Umbral Similitud
        tk.Label(
            panel_top, text="Similitud %:", bg="#FFFFFF", fg="#1F2937", font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 6))
        self.entry_umbral = tk.Entry(
            panel_top, width=6, font=("Segoe UI", 9), relief="solid", bd=1, justify="center"
        )
        self.entry_umbral.insert(0, "70")
        self.entry_umbral.pack(side="left", padx=(0, 14), ipady=4)

        # Botón Teal: Alternar Filtro Estado (estilo "TRM Hoy")
        self.btn_estado = tk.Button(
            panel_top,
            text="Cambiar Filtro Estado",
            bg="#0E7490",
            fg="#FFFFFF",
            activebackground="#0C6178",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self.alternar_filtro_estado,
        )
        self.btn_estado.pack(side="left", padx=(0, 10))

        # Botón Azul: Buscar (estilo "Definir Método")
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

        # Indicador azul de estado activo (estilo "Método: No definido")
        self.lbl_filtro_activo = tk.Label(
            panel_top,
            text="Estado: Adjudicado / Celebrado",
            bg="#FFFFFF",
            fg="#1D63DC",
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_filtro_activo.pack(side="left", padx=(0, 12))

        # Info NIT calculado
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
            text="Resultados y contratos encontrados",
            bg="#F2F4F8",
            fg="#111827",
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_titulo_tabla.pack(pady=(2, 6))

        # --- CONTENEDOR DE TABLA ---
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

        self.tree.bind("<Double-1>", self._abrir_detalle_fila)
        self._configurar_columnas_contratos()

        # --- BARRA INFERIOR DE ESTADO Y BOTONES ---
        barra_inferior = tk.Frame(self, bg="#F2F4F8")
        barra_inferior.pack(fill="x", padx=16, pady=(2, 14))

        self.lbl_status = tk.Label(
            barra_inferior,
            text="Listo. Ingresa un NIT o nombre de consorcio y presiona 'Buscar en SECOP'. (Doble clic en una fila para ver enlace)",
            bg="#F2F4F8",
            fg="#374151",
            font=("Segoe UI", 9),
        )
        self.lbl_status.pack(side="left")

        # Botón Verde (derecha): Exportar a Excel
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

        # Botón Rojo (centro-derecha): Limpiar Tabla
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

        # Botón Azul (izquierda del grupo): Alternar Contratos / Proveedores SECOP II
        self.btn_cambiar_vista = tk.Button(
            barra_inferior,
            text="Ver Proveedores SECOP II",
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

        self.bind("<Return>", lambda _e: self.iniciar_busqueda())

    def _configurar_columnas_contratos(self):
        columnas = [
            ("similitud", "SIMILITUD %", 95, "center"),
            ("estado", "ESTADO", 110, "center"),
            ("proceso", "N° PROCESO / CONTRATO", 155, "center"),
            ("modalidad", "MODALIDAD", 210, "w"),
            ("nit", "NIT REGISTRADO", 120, "center"),
            ("contratista", "CONTRATISTA / CONSORCIO", 250, "w"),
            ("entidad", "ENTIDAD CONTRATANTE", 230, "w"),
            ("valor", "VALOR CONTRATO", 145, "e"),
            ("fecha", "FECHA FIRMA", 100, "center"),
            ("fuente", "FUENTE", 85, "center"),
        ]
        self.tree["columns"] = [c[0] for c in columnas]
        for col_id, titulo, ancho, alineacion in columnas:
            self.tree.heading(col_id, text=titulo)
            self.tree.column(col_id, width=ancho, anchor=alineacion)

        self.tree.tag_configure("celebrado", background="#FFFFFF")
        self.tree.tag_configure("adjudicado", background="#F8FAFC")

    def _configurar_columnas_proveedores(self):
        columnas = [
            ("similitud", "SIMILITUD %", 95, "center"),
            ("nit", "NIT", 130, "center"),
            ("nombre", "NOMBRE PROVEEDOR / CONSORCIO", 310, "w"),
            ("grupo", "ES CONSORCIO / UT", 140, "center"),
            ("rep_legal", "REPRESENTANTE LEGAL", 250, "w"),
            ("id_rep", "ID REP. LEGAL", 130, "center"),
            ("ubicacion", "DEPARTAMENTO / MUNICIPIO", 210, "w"),
        ]
        self.tree["columns"] = [c[0] for c in columnas]
        for col_id, titulo, ancho, alineacion in columnas:
            self.tree.heading(col_id, text=titulo)
            self.tree.column(col_id, width=ancho, anchor=alineacion)

    def alternar_filtro_estado(self):
        nuevo = not self.solo_adj_cel.get()
        self.solo_adj_cel.set(nuevo)
        if nuevo:
            self.lbl_filtro_activo.config(text="Estado: Adjudicado / Celebrado", fg="#1D63DC")
        else:
            self.lbl_filtro_activo.config(text="Estado: Todos los estados", fg="#0E7490")

    def iniciar_busqueda(self):
        nit = self.entry_nit.get().strip()
        nombre = self.entry_nombre.get().strip()
        if not nit and not nombre:
            messagebox.showwarning("Datos incompletos", "Ingresa al menos un NIT o una Razón Social / Consorcio.")
            return

        try:
            umbral = float(self.entry_umbral.get().strip() or 70)
        except ValueError:
            messagebox.showerror("Valor inválido", "El porcentaje de similitud debe ser un número (ej. 70).")
            return

        if nit:
            info = limpiar_nit(nit)
            self.lbl_nit_info.config(text=f"NIT Base: {info['base']} | DV DIAN: {info['dv_calculado']}")
        else:
            self.lbl_nit_info.config(text="")

        self.btn_buscar.config(state="disabled", text="Buscando...")
        self.lbl_status.config(text="Consultando API oficial de Colombia Compra Eficiente (datos.gov.co)...")

        hilo = threading.Thread(
            target=self._ejecutar_consulta_background,
            args=(nit, nombre, umbral, self.solo_adj_cel.get()),
            daemon=True,
        )
        hilo.start()

    def _ejecutar_consulta_background(self, nit: str, nombre: str, umbral: float, solo_adj_cel: bool):
        try:
            buscador = BuscadorSimilitudSecop(umbral_similitud=umbral)
            res = buscador.ejecutar_busqueda(
                nit_objetivo=nit,
                nombre_objetivo=nombre,
                solo_adjudicado_celebrado=solo_adj_cel,
            )
            self.after(0, lambda: self._mostrar_resultados(res))
        except Exception as exc:
            self.after(0, lambda: self._mostrar_error(str(exc)))

    def _mostrar_resultados(self, res: dict[str, pd.DataFrame]):
        self.resultados = res
        self.btn_buscar.config(state="normal", text="Buscar en SECOP")
        self.vista_actual = "contratos"
        self.btn_cambiar_vista.config(text="Ver Proveedores SECOP II")
        self._renderizar_tabla_actual()

        n_c = len(res["contratos"])
        n_p = len(res["proveedores_s2"])
        self.lbl_status.config(
            text=f"Consulta finalizada: {n_c} contratos encontrados y {n_p} proveedores en SECOP II."
        )

    def _mostrar_error(self, mensaje: str):
        self.btn_buscar.config(state="normal", text="Buscar en SECOP")
        self.lbl_status.config(text="Error al consultar SECOP.")
        messagebox.showerror("Error de conexión", f"No se pudo completar la consulta:\n{mensaje}")

    def _renderizar_tabla_actual(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        if self.vista_actual == "contratos":
            self.lbl_titulo_tabla.config(text="Resultados y contratos encontrados")
            self._configurar_columnas_contratos()
            df = self.resultados["contratos"]
            for idx, row in df.iterrows():
                tag = "celebrado" if "CELEBRAD" in str(row["Estado"]).upper() else "adjudicado"
                self.tree.insert(
                    "",
                    "end",
                    iid=str(idx),
                    values=(
                        f"{row['Similitud_%']:.1f}%",
                        row["Estado"],
                        row["Proceso_Contrato"],
                        row["Modalidad"],
                        row["NIT_Registrado"],
                        row["Contratista_o_Consorcio"],
                        row["Entidad_Contratante"],
                        formatear_moneda(row["Valor_Contrato"]),
                        row["Fecha_Firma"],
                        row["Fuente"],
                    ),
                    tags=(tag,),
                )
        else:
            self.lbl_titulo_tabla.config(text="Directorio de Proveedores y Consorcios (SECOP II)")
            self._configurar_columnas_proveedores()
            df = self.resultados["proveedores_s2"]
            for idx, row in df.iterrows():
                ubicacion = f"{row['Departamento']} - {row['Municipio']}".strip(" -")
                self.tree.insert(
                    "",
                    "end",
                    iid=str(idx),
                    values=(
                        f"{row['Similitud_%']:.1f}%",
                        row["NIT"],
                        row["Nombre_Proveedor"],
                        row["Es_Consorcio_Grupo"],
                        row["Representante_Legal"],
                        row["ID_Rep_Legal"],
                        ubicacion,
                    ),
                )

    def alternar_vista_tabla(self):
        if self.vista_actual == "contratos":
            self.vista_actual = "proveedores"
            self.btn_cambiar_vista.config(text="Ver Contratos Encontrados")
        else:
            self.vista_actual = "contratos"
            self.btn_cambiar_vista.config(text="Ver Proveedores SECOP II")
        self._renderizar_tabla_actual()

    def limpiar_tabla(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.resultados = {"contratos": pd.DataFrame(), "proveedores_s2": pd.DataFrame()}
        self.lbl_status.config(text="Resultados limpiados.")

    def _abrir_detalle_fila(self, _event):
        if self.vista_actual != "contratos":
            return
        seleccion = self.tree.selection()
        if not seleccion:
            return
        idx = int(seleccion[0])
        fila = self.resultados["contratos"].loc[idx]
        url = str(fila.get("URL", "")).strip()
        detalle = (
            f"Proceso / Contrato: {fila['Proceso_Contrato']}\n"
            f"Estado: {fila['Estado']}\n"
            f"Modalidad: {fila['Modalidad']}\n"
            f"Contratista: {fila['Contratista_o_Consorcio']} (NIT: {fila['NIT_Registrado']})\n"
            f"Entidad: {fila['Entidad_Contratante']}\n"
            f"Valor: {formatear_moneda(fila['Valor_Contrato'])}\n\n"
            f"Objeto:\n{fila['Objeto']}"
        )
        if url.startswith("http"):
            if messagebox.askyesno("Detalle del Contrato", f"{detalle}\n\n¿Deseas abrir el enlace del proceso en el navegador?"):
                webbrowser.open(url)
        else:
            messagebox.showinfo("Detalle del Contrato", detalle)

    def exportar_excel(self):
        if self.resultados["contratos"].empty and self.resultados["proveedores_s2"].empty:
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