CREATE TABLE IF NOT EXISTS departamentos (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre            VARCHAR(25) NOT NULL
);

CREATE TABLE IF NOT EXISTS empleados (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre            VARCHAR(25) NOT NULL,
    email             VARCHAR(200),
    salario           INT,
    departamento_id   INTEGER REFERENCES departamentos(id)
);

CREATE TABLE IF NOT EXISTS proyectos (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre            VARCHAR(25) NOT NULL,
    fecha_inicio      DATE,
    departamento_id   INTEGER REFERENCES departamentos(id)
);


INSERT INTO departamentos (nombre) VALUES
    ('Ventas'), ('Tecnología'), ('Legal'), ('I+D');

INSERT INTO empleados
    (nombre, email, salario, departamento_id)
VALUES
    ('Ana',   'ana@empresa.com',   52000, 2),
    ('Luis',  'luis@empresa.com',  38000, 2),
    ('Marta', 'marta@empresa.com', 45000, 1),
    ('Pablo', 'pablo@empresa.com', 31000, 1),
    ('Sara',  'sara@empresa.com',  29000, NULL);

INSERT INTO proyectos
    (nombre, fecha_inicio, departamento_id)
VALUES
    ('Web nueva',         '2026-09-01', 2),
    ('App móvil',         '2026-11-15', 2),
    ('Campaña de verano', '2027-05-01', 1);


SELECT *
FROM empleados
WHERE departamento_id IS NULL;

SELECT *
FROM departamentos
INNER JOIN empleados
ON departamentos.id = empleados.departamento_id;
