"""Form input pemain (nama, usia, jenis kelamin) sebelum tes dimulai."""
import tkinter.messagebox as messagebox

import customtkinter

from logging_setup import log_exception


class MyTextboxFrame(customtkinter.CTkFrame):
    def __init__(self, master, title, values, scale=1.0):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.values = values
        self.title = title

        self.title = customtkinter.CTkLabel(self, text=self.title, fg_color="gray", text_color="white", font=("Helvetica", int(30 * scale)), corner_radius=6)
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")

        self.textbox = customtkinter.CTkTextbox(master=self, width=100, height=10, corner_radius=0, font=("Helvetica", int(50 * scale)))
        self.textbox.grid(row=1, column=0, padx=10, pady=(10, 10), sticky="nsew")

    def get(self):
        str_name = self.textbox.get('0.0', '10.0')
        str_name = str_name.rstrip()
        return str_name


class MyRadiobuttonFrame(customtkinter.CTkFrame):
    def __init__(self, master, title, values, scale=1.0):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)
        self.values = values
        self.title = title
        self.radiobuttons = []
        self.variable = customtkinter.StringVar(value="")

        self.title = customtkinter.CTkLabel(self, text=self.title, fg_color="gray", text_color="white", font=("Helvetica", int(30 * scale)), corner_radius=6)
        self.title.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="ew")

        for i, value in enumerate(self.values):
            self.grid_rowconfigure(i + 1, weight=1)
            radiobutton = customtkinter.CTkRadioButton(
                self, text=value, value=value, variable=self.variable, font=("Helvetica", int(30 * scale)),
                radiobutton_width=int(22 * scale), radiobutton_height=int(22 * scale))
            radiobutton.grid(row=i + 1, column=0, padx=10, pady=(10, 0), sticky="w")
            self.radiobuttons.append(radiobutton)

    def get(self):
        return self.variable.get()

    def set(self, value):
        self.variable.set(value)


class App_Input(customtkinter.CTk):
    def __init__(self):
        super().__init__()
        self.result = None              # (nama, usia, gender) bila pemain menekan SUBMIT

        self.title("User Input")

        # Layar penuh (maximized); form di tengah, lebar setengah layar, font mengikuti tinggi layar
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{sw}x{sh}+0+0")
        self.after(0, self._maximize)
        scale = max(0.9, min(2.5, sh / 1080 * 1.4))

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        form = customtkinter.CTkFrame(self, width=int(sw * 0.5), height=int(sh * 0.6), fg_color="transparent")
        form.grid(row=0, column=0)          # tanpa sticky: berada di tengah layar
        form.grid_propagate(False)
        form.grid_columnconfigure((0, 1), weight=1, uniform="col")
        form.grid_rowconfigure(0, weight=3)
        form.grid_rowconfigure(1, weight=4)
        form.grid_rowconfigure(2, weight=1)

        self.textbox_frame_0 = MyTextboxFrame(form, "Nick Name", values=" ", scale=scale)
        self.textbox_frame_0.grid(row=0, column=0, padx=10, columnspan=2, pady=(5, 0), sticky="nsew")

        self.textbox_frame_1 = MyTextboxFrame(form, "Age", values=" ", scale=scale)
        self.textbox_frame_1.grid(row=1, column=0, padx=10, pady=(10, 0), sticky="nsew")

        self.radiobutton_frame_0 = MyRadiobuttonFrame(form, "Gender", values=["male", "female"], scale=scale)
        self.radiobutton_frame_0.grid(row=1, column=1, padx=(0, 10), pady=(10, 0), sticky="nsew")

        self.button = customtkinter.CTkButton(form, text="SUBMIT", command=self.button_callback,
                                              font=("Helvetica", int(30 * scale)), height=int(40 * scale))
        self.button.grid(row=2, column=0, padx=10, pady=10, sticky="ew", columnspan=2)

    def _maximize(self):
        try:
            self.state('zoomed')            # Windows
        except Exception:
            try:
                self.attributes('-zoomed', True)    # Linux
            except Exception:
                pass

    def report_callback_exception(self, exc, val, tb):
        """Capture tkinter callback exceptions with full traceback."""
        log_exception("Tk callback exception (App_Input)", exc, val, tb)

    def button_callback(self):
        try:
            name = self.textbox_frame_0.get().strip()
            age = self.textbox_frame_1.get().strip()
            gender = self.radiobutton_frame_0.get()

            if not name:
                raise ValueError("Nama tidak boleh kosong")
            if not age.isdigit():
                raise ValueError("Usia harus berupa angka")
            if not gender:
                raise ValueError("Silakan pilih jenis kelamin")

            age_int = int(age)
            print("Name   :", name)
            print("Age    :", age_int)
            print("Gender :", gender)

            self.result = (name, age_int, gender)
            self.destroy()

        except ValueError as e:
            messagebox.showerror("Input Error", str(e))
        except Exception as e:
            print(f"Unexpected error: {e}")
            messagebox.showerror("Error", "Terjadi kesalahan saat memproses input")


def ask_player():
    """Tampilkan form input pemain. Kembalikan (nama, usia, gender), atau None bila ditutup tanpa SUBMIT."""
    form = App_Input()
    form.mainloop()
    return form.result
